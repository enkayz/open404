"""Command-line entrypoint (`open404`) using Python 3.11+ stdlib argparse."""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

from open404 import __version__
from open404.config import (
    USER_KEYS,
    config_path,
    list_backups,
    load_config,
    reset_config,
    restore_backup,
    set_config_value,
)
from open404.core.constants import ROLAND_USB_VID
from open404.core.models import MidiMode
from open404.daw.als_to_sp import convert_als_to_sp_project
from open404.daw.m4l_builder import build_all_m4l_devices
from open404.daw.sp_to_als import convert_sp_project_to_als
from open404.doctor import run_doctor
from open404.formats.padconf import PadConfOverlay
from open404.formats.pict_bmp import render_project_boot_bmp, write_boot_bmp
from open404.formats.sdcard import validate_sd_tree
from open404.formats.smp import smp_to_wav, wav_to_smp
from open404.transport.link_osc_daemon import Open404BridgeDaemon, SimulatedLinkSession
from open404.transport.midi_driver import InMemoryMidiTransport, SP404MidiEngine
from open404.transport.serial_cdc import discover_roland_cdc_devices


def _add_write_guard_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="Preview planned writes without modifying disk (default).",
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Execute disk writes (creates timestamped .bak backups before overwriting).",
    )


def _cmd_padconf_inspect(args: argparse.Namespace) -> int:
    overlay = PadConfOverlay.from_file(Path(args.padconf))
    project = overlay.to_project()
    print(f"File: {args.padconf} ({len(overlay)} bytes)")
    print(f"Project: {project.name} | BPM: {project.bpm:.2f} | Legacy upgraded: {overlay.upgraded_from_legacy}")
    populated = project.populated_pads
    print(f"Populated pads: {len(populated)} / 160")
    for pad in populated:
        print(
            f"  {pad.label}: '{pad.name}' ch={pad.channels} bpm={pad.bpm:.2f} "
            f"frames=[{pad.start_frame}..{pad.end_frame}] loop={pad.loop_mode.name}@{pad.loop_frame} "
            f"gate={pad.gate} rev={pad.reverse} mg={pad.mute_group} bus={pad.bus_route.name}"
        )
    return 0


def _cmd_padconf_diff(args: argparse.Namespace) -> int:
    before = PadConfOverlay.from_file(Path(args.before))
    after = PadConfOverlay.from_file(Path(args.after))
    print(before.format_diff(after))
    return 0


def _cmd_sp_to_als(args: argparse.Namespace) -> int:
    dry_run = not args.confirm
    report = convert_sp_project_to_als(
        Path(args.project_dir),
        Path(args.output_dir),
        set_name=args.name,
        template_als=Path(args.template_als) if args.template_als else None,
        single_rack=args.single_rack,
        dry_run=dry_run,
        confirm=args.confirm,
    )
    mode_txt = "DRY-RUN" if report.dry_run else "WRITTEN"
    print(f"[{mode_txt}] {report.als_path}")
    print(f"  Samples: {report.samples_exported} | Patterns: {report.patterns_exported} | Single Rack: {report.single_rack}")
    if report.backups_created:
        print(f"  Backups: {len(report.backups_created)}")
    return 0


def _cmd_als_to_sp(args: argparse.Namespace) -> int:
    dry_run = not args.confirm
    existing_raw = Path(args.existing_padconf).read_bytes() if args.existing_padconf else None
    report = convert_als_to_sp_project(
        Path(args.als_path),
        Path(args.output_dir),
        project_number=args.project_number,
        existing_padconf=existing_raw,
        auto_mono=args.auto_mono,
        normalize=args.normalize,
        quantize_grid_ticks=args.quantize_ticks,
        write_import_mirror=args.import_mirror,
        dry_run=dry_run,
        confirm=args.confirm,
    )
    mode_txt = "DRY-RUN" if report.sd_report.dry_run else "WRITTEN"
    print(f"[{mode_txt}] {report.project_dir} ({report.tempo_bpm:.2f} BPM)")
    print(
        f"  Samples: {report.samples_imported} (mono-collapsed: {report.mono_collapsed}) | "
        f"Patterns: {report.patterns_compiled}"
    )
    return 0


def _cmd_transcode_smp(args: argparse.Namespace) -> int:
    dry_run = not args.confirm
    src = Path(args.input)
    dst = Path(args.output)
    if src.suffix.lower() == ".smp":
        summary = smp_to_wav(src, dst, dry_run=dry_run, confirm=args.confirm)
    else:
        summary = wav_to_smp(
            src,
            dst,
            reject_float=args.reject_float,
            auto_mono=args.auto_mono,
            normalize=args.normalize,
            dry_run=dry_run,
            confirm=args.confirm,
        )
    status = "WRITTEN" if summary.written else "DRY-RUN"
    print(
        f"[{status}] {src} -> {summary.output_path} | "
        f"{summary.sample_rate}Hz {summary.bit_depth}-bit {summary.channels}ch "
        f"({summary.num_frames} frames, mono_collapsed={summary.collapsed_to_mono})"
    )
    return 0


def _cmd_build_m4l(args: argparse.Namespace) -> int:
    dry_run = not args.confirm
    planned = build_all_m4l_devices(
        Path(args.output_dir),
        dry_run=dry_run,
        confirm=args.confirm,
    )
    status = "DRY-RUN" if dry_run else "WRITTEN"
    print(f"[{status}] Max for Live artifacts ({len(planned)}):")
    for p in planned:
        print(f"  {p}")
    return 0


def _cmd_render_boot_bmp(args: argparse.Namespace) -> int:
    dry_run = not args.confirm
    banks = [b.strip().upper() for b in args.banks.split(",") if b.strip()]
    date_str = args.date or datetime.now(timezone.utc).strftime("%Y%m%d")
    bmp_bytes = render_project_boot_bmp(
        set_name=args.set_name,
        bpm=args.bpm,
        date_str=date_str,
        populated_banks=banks,
    )
    out = Path(args.output)
    backup = write_boot_bmp(out, bmp_bytes, dry_run=dry_run, confirm=args.confirm)
    status = "DRY-RUN" if dry_run else "WRITTEN"
    print(f"[{status}] {out} ({len(bmp_bytes)} bytes, backup={backup})")
    return 0


def _cmd_validate_sd(args: argparse.Namespace) -> int:
    if not args.root:
        print(
            "error: no SD root given; pass a path or run: open404 config set sd_root /path/to/SD",
            file=sys.stderr,
        )
        return 2
    report = validate_sd_tree(Path(args.root), filesystem=args.filesystem)
    print(f"Root: {report.root} | Projects: {report.projects_found} | Valid: {report.is_valid}")
    for issue in report.issues:
        print(f"  [{issue.severity.upper()}] {issue.path}: {issue.message}")
    return 0 if report.is_valid else 2


def _cmd_config(args: argparse.Namespace) -> int:
    action = args.config_cmd
    if action == "path":
        print(config_path())
        return 0
    if action == "show":
        res = load_config(auto_repair=True)
        print(json.dumps(res.config, indent=2, sort_keys=True))
        print(f"Config path: {config_path()}")
        return 0
    if action == "set":
        try:
            updated = set_config_value(args.key, args.value)
        except (KeyError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            print(f"valid keys: {', '.join(USER_KEYS)}", file=sys.stderr)
            return 2
        print(f"Set {args.key} = {updated[args.key]!r}")
        return 0
    if action == "reset":
        fresh = reset_config()
        print(f"Reset configuration to defaults at {config_path()}")
        print(json.dumps(fresh, indent=2, sort_keys=True))
        return 0
    if action == "backups":
        found = list_backups()
        if not found:
            print("No config backups found.")
            return 0
        for idx, bpath in enumerate(found, start=1):
            print(f"{idx:2d}. {bpath}")
        return 0
    if action == "recover":
        if args.from_file:
            try:
                _cfg, used = restore_backup(args.from_file)
            except (FileNotFoundError, ValueError) as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 2
            print(f"Recovered config from backup: {used}")
            return 0
        try:
            _cfg, used = restore_backup()
            print(f"Recovered config from backup: {used}")
            return 0
        except FileNotFoundError:
            res = load_config(auto_repair=True)
            print(f"No backup found; config source: {res.source}")
            for msg in res.messages:
                print(f"  - {msg}")
            return 0
    return 2


def _cmd_doctor(args: argparse.Namespace) -> int:
    return run_doctor(fix=args.fix)


def _cmd_cdc_inspect(args: argparse.Namespace) -> int:
    _unused = args
    devices = discover_roland_cdc_devices()
    if not devices:
        print(f"No Roland USB CDC ACM devices (VID 0x{ROLAND_USB_VID:04X}) detected.")
        return 0
    for dev in devices:
        print(
            f"Port: {dev.port} | VID: 0x{dev.vid or 0:04X} | PID: 0x{dev.pid or 0:04X} | "
            f"SP-404MKII={dev.is_roland_sp404mk2} | {dev.description}"
        )
    return 0


def _cmd_daemon(args: argparse.Namespace) -> int:
    transport = InMemoryMidiTransport()
    engine = SP404MidiEngine(transport, mode=MidiMode(args.midi_mode))
    link = SimulatedLinkSession(tempo=args.bpm)
    daemon = Open404BridgeDaemon(
        engine,
        link,
        osc_host=args.osc_host,
        osc_port=args.osc_port,
        idle_safe=not args.no_idle_safe,
    )

    async def _run() -> None:
        bound_port = await daemon.start()
        print(
            f"Open404 bridge daemon listening on osc://{args.osc_host}:{bound_port} "
            f"(bpm={args.bpm:.2f}, idle_safe={not args.no_idle_safe})"
        )
        try:
            await daemon.run_clock_loop(duration_s=args.duration)
        finally:
            daemon.stop()
            print(f"Daemon stopped. Clocks emitted: {daemon.clock.clocks_sent}")

    asyncio.run(_run())
    return 0


def build_parser() -> argparse.ArgumentParser:
    cfg_result = load_config(auto_repair=True)
    if cfg_result.recovered or cfg_result.repaired:
        for msg in cfg_result.messages:
            print(f"open404: config {msg}", file=sys.stderr)
    cfg = cfg_result.config

    parser = argparse.ArgumentParser(
        prog="open404",
        description=(
            "Open404-Live: SP-404MKII <-> Ableton Live integration suite. "
            "Not affiliated with or endorsed by Roland Corporation or Ableton AG."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"open404 {__version__}",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_insp = sub.add_parser("padconf-inspect", help="Inspect a 52,000-byte PADCONF.BIN file")
    p_insp.add_argument("padconf")
    p_insp.set_defaults(func=_cmd_padconf_inspect)

    p_diff = sub.add_parser("padconf-diff", help="Diff two PADCONF.BIN files by field")
    p_diff.add_argument("before")
    p_diff.add_argument("after")
    p_diff.set_defaults(func=_cmd_padconf_diff)

    p_s2a = sub.add_parser("sp-to-als", help="Convert SP-404 PROJECT_nn to Ableton Project Folder")
    p_s2a.add_argument("project_dir")
    p_s2a.add_argument("output_dir")
    p_s2a.add_argument("--name", default=None)
    p_s2a.add_argument("--template-als", default=None)
    p_s2a.add_argument("--single-rack", action="store_true")
    _add_write_guard_flags(p_s2a)
    p_s2a.set_defaults(func=_cmd_sp_to_als)

    p_a2s = sub.add_parser("als-to-sp", help="Convert Ableton .als Set to SP-404 PROJECT_nn")
    p_a2s.add_argument("als_path")
    p_a2s.add_argument("output_dir")
    p_a2s.add_argument("--project-number", type=int, default=1)
    p_a2s.add_argument("--existing-padconf", default=None)
    p_a2s.add_argument("--auto-mono", action="store_true")
    p_a2s.add_argument("--normalize", action="store_true")
    p_a2s.add_argument("--quantize-ticks", type=int, default=None)
    p_a2s.add_argument("--import-mirror", action="store_true")
    _add_write_guard_flags(p_a2s)
    p_a2s.set_defaults(func=_cmd_als_to_sp)

    p_tx = sub.add_parser("transcode-smp", help="Convert .SMP <-> 48kHz 16-bit PCM WAV")
    p_tx.add_argument("input")
    p_tx.add_argument("output")
    p_tx.add_argument("--reject-float", action="store_true")
    p_tx.add_argument("--auto-mono", action="store_true")
    p_tx.add_argument("--normalize", action="store_true")
    _add_write_guard_flags(p_tx)
    p_tx.set_defaults(func=_cmd_transcode_smp)

    p_m4l = sub.add_parser("build-m4l", help="Generate Max for Live .maxpat and .amxd containers")
    p_m4l.add_argument("--output-dir", default="max_for_live")
    _add_write_guard_flags(p_m4l)
    p_m4l.set_defaults(func=_cmd_build_m4l)

    p_bmp = sub.add_parser("render-boot-bmp", help="Render 128x64 1-bit OLED startup BMP")
    p_bmp.add_argument("set_name")
    p_bmp.add_argument("--bpm", type=float, default=120.0)
    p_bmp.add_argument("--banks", default="A,B")
    p_bmp.add_argument("--date", default=None)
    p_bmp.add_argument("-o", "--output", default="startup_1.bmp")
    _add_write_guard_flags(p_bmp)
    p_bmp.set_defaults(func=_cmd_render_boot_bmp)

    p_val = sub.add_parser("validate-sd", help="Validate SP-404MKII SD directory for FAT32/exFAT")
    p_val.add_argument("root", nargs="?", default=cfg["sd_root"] or None)
    p_val.add_argument("--filesystem", choices=["fat32", "exfat"], default="exfat")
    p_val.set_defaults(func=_cmd_validate_sd)

    p_cdc = sub.add_parser("cdc-inspect", help="Read-only discovery of Roland VID 0x0582 CDC devices")
    p_cdc.set_defaults(func=_cmd_cdc_inspect)

    p_dmn = sub.add_parser("daemon", help="Run idle-safe 24 PPQN Link/OSC bridge daemon")
    p_dmn.add_argument("--bpm", type=float, default=cfg["daemon_bpm"])
    p_dmn.add_argument("--osc-host", default=cfg["osc_host"])
    p_dmn.add_argument("--osc-port", type=int, default=cfg["osc_port"])
    p_dmn.add_argument("--midi-mode", choices=["mode_a", "mode_b"], default=cfg["midi_mode"])
    p_dmn.add_argument("--no-idle-safe", action="store_true")
    p_dmn.add_argument("--duration", type=float, default=0.2)
    p_dmn.add_argument("--dry-run", action="store_true", default=True)
    p_dmn.set_defaults(func=_cmd_daemon, no_idle_safe=not cfg["idle_safe_clock"])

    p_cfg = sub.add_parser("config", help="View, edit, back up, or recover Open404 config")
    cfg_sub = p_cfg.add_subparsers(dest="config_cmd", required=True)
    cfg_sub.add_parser("show", help="Print effective configuration as JSON")
    cfg_sub.add_parser("path", help="Print config.json path")
    p_cfg_set = cfg_sub.add_parser("set", help="Set a user configuration key")
    p_cfg_set.add_argument("key")
    p_cfg_set.add_argument("value")
    cfg_sub.add_parser("reset", help="Reset user settings to defaults (keeps install record)")
    cfg_sub.add_parser("backups", help="List saved config backups newest first")
    p_cfg_rec = cfg_sub.add_parser("recover", help="Restore config from backup or auto-repair")
    p_cfg_rec.add_argument("--from", dest="from_file", default=None)
    p_cfg.set_defaults(func=_cmd_config)

    p_doc = sub.add_parser("doctor", help="Check Python, config, install paths, and optional extras")
    p_doc.add_argument("--fix", action="store_true", help="Auto-repair config and broken install")
    p_doc.set_defaults(func=_cmd_doctor)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
