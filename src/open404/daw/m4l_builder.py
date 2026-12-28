"""Max for Live (.maxpat JSON + binary .amxd container) generator & packer."""

from __future__ import annotations

import json
from pathlib import Path
import struct
from typing import Any

from open404.core.constants import (
    BANK_NAMES,
    BUS_NAMES,
    BUS_WIRE_CHANNELS,
    FX_CC_CTRL1,
    FX_CC_CTRL2,
    FX_CC_CTRL3,
    FX_CC_CTRL4,
    FX_CC_CTRL5,
    FX_CC_CTRL6,
    FX_CC_GRAB,
    FX_CC_SELECT,
    INPUT_FX_CATALOG,
    MFX_CATALOG,
    PADS_PER_BANK,
)
from open404.formats.padconf import create_timestamped_backup

AMXD_DEVICE_MIDI = "mmmm"
AMXD_DEVICE_AUDIO = "aaaa"
AMXD_DEVICE_INSTRUMENT = "iiii"
AMXD_META_VERSION = 7


def _box(
    box_id: str,
    maxclass: str,
    text: str | None = None,
    *,
    numinlets: int = 1,
    numoutlets: int = 1,
    outlettype: list[str] | None = None,
    patching_rect: list[float] | None = None,
    presentation_rect: list[float] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": box_id,
        "maxclass": maxclass,
        "numinlets": numinlets,
        "numoutlets": numoutlets,
        "outlettype": outlettype if outlettype is not None else [""],
        "patching_rect": patching_rect or [20.0, 20.0, 100.0, 22.0],
    }
    if text is not None:
        body["text"] = text
    if presentation_rect is not None:
        body["presentation"] = 1
        body["presentation_rect"] = presentation_rect
    if extra:
        body.update(extra)
    return {"box": body}


def _line(src_id: str, src_out: int, dst_id: str, dst_in: int) -> dict[str, Any]:
    return {"patchline": {"source": [src_id, src_out], "destination": [dst_id, dst_in]}}


def _wrap_patcher(
    title: str,
    boxes: list[dict[str, Any]],
    lines: list[dict[str, Any]],
    *,
    device_width: int = 560,
    device_height: int = 170,
    open_in_presentation: int = 1,
) -> dict[str, Any]:
    return {
        "patcher": {
            "fileversion": 1,
            "appversion": {
                "major": 8,
                "minor": 6,
                "revision": 2,
                "architecture": "x64",
                "modernui": 1,
            },
            "classnamespace": "box",
            "rect": [100.0, 100.0, float(device_width + 120), float(device_height + 240)],
            "openinpresentation": open_in_presentation,
            "devicewidth": float(device_width),
            "description": f"{title} - Open404-Live Max for Live Device",
            "boxes": boxes,
            "lines": lines,
        }
    }


def _live_dial_box(
    box_id: str,
    shortname: str,
    longname: str,
    *,
    x: float,
    y: float,
    default_val: float = 64.0,
    val_max: float = 127.0,
    unitstyle: int = 0,
) -> dict[str, Any]:
    return _box(
        box_id,
        "live.dial",
        numinlets=1,
        numoutlets=2,
        outlettype=["", "float"],
        patching_rect=[x, y + 180.0, 48.0, 48.0],
        presentation_rect=[x, y, 48.0, 48.0],
        extra={
            "parameter_enable": 1,
            "varname": shortname,
            "saved_attribute_attributes": {
                "valueof": {
                    "parameter_longname": longname,
                    "parameter_shortname": shortname,
                    "parameter_type": 1,
                    "parameter_mmin": 0.0,
                    "parameter_mmax": val_max,
                    "parameter_initial_enable": 1,
                    "parameter_initial": [default_val],
                    "parameter_unitstyle": unitstyle,
                }
            },
        },
    )


def build_bus_recall_maxpat() -> dict[str, Any]:
    """Build Open404_Bus_Recall.maxpat: 5 FX Bus tabs, 37 MFX/17 Input FX menus, 6 dials, EFX Grab."""
    boxes: list[dict[str, Any]] = [
        _box(
            "obj_thisdev",
            "live.thisdevice",
            numinlets=1,
            numoutlets=3,
            outlettype=["bang", "int", "int"],
            patching_rect=[20.0, 20.0, 100.0, 22.0],
        ),
        _box(
            "obj_tab",
            "live.tab",
            numinlets=1,
            numoutlets=3,
            outlettype=["", "", "float"],
            patching_rect=[20.0, 60.0, 280.0, 24.0],
            presentation_rect=[12.0, 10.0, 290.0, 24.0],
            extra={
                "parameter_enable": 1,
                "varname": "BusSelectTab",
                "saved_attribute_attributes": {
                    "valueof": {
                        "parameter_longname": "FX Bus Select",
                        "parameter_shortname": "Bus",
                        "parameter_type": 2,
                        "parameter_enum": list(BUS_NAMES),
                        "parameter_initial_enable": 1,
                        "parameter_initial": [0],
                    }
                },
            },
        ),
        _box(
            "obj_ch_add",
            "newobj",
            "+ 1",
            numinlets=2,
            numoutlets=1,
            outlettype=["int"],
            patching_rect=[20.0, 100.0, 36.0, 22.0],
        ),
        _box(
            "obj_mfx_menu",
            "live.menu",
            numinlets=1,
            numoutlets=3,
            outlettype=["", "", "float"],
            patching_rect=[140.0, 100.0, 180.0, 20.0],
            presentation_rect=[12.0, 44.0, 165.0, 20.0],
            extra={
                "parameter_enable": 1,
                "varname": "MFXSelect",
                "saved_attribute_attributes": {
                    "valueof": {
                        "parameter_longname": "Bus 1-4 MFX Select (CC 83)",
                        "parameter_shortname": "MFX",
                        "parameter_type": 2,
                        "parameter_enum": [MFX_CATALOG[i] for i in range(38)],
                        "parameter_initial_enable": 1,
                        "parameter_initial": [0],
                    }
                },
            },
        ),
        _box(
            "obj_ifx_menu",
            "live.menu",
            numinlets=1,
            numoutlets=3,
            outlettype=["", "", "float"],
            patching_rect=[340.0, 100.0, 180.0, 20.0],
            presentation_rect=[185.0, 44.0, 155.0, 20.0],
            extra={
                "parameter_enable": 1,
                "varname": "InputFXSelect",
                "saved_attribute_attributes": {
                    "valueof": {
                        "parameter_longname": "Input FX Select (Ch5 CC 83)",
                        "parameter_shortname": "InputFX",
                        "parameter_type": 2,
                        "parameter_enum": [INPUT_FX_CATALOG[i] for i in range(18)],
                        "parameter_initial_enable": 1,
                        "parameter_initial": [0],
                    }
                },
            },
        ),
        _box(
            "obj_grab",
            "live.text",
            numinlets=1,
            numoutlets=2,
            outlettype=["", ""],
            patching_rect=[340.0, 60.0, 90.0, 22.0],
            presentation_rect=[312.0, 10.0, 90.0, 24.0],
            extra={
                "parameter_enable": 1,
                "text": "EFX Grab",
                "texton": "GRAB ON",
                "varname": "EFXGrabToggle",
                "saved_attribute_attributes": {
                    "valueof": {
                        "parameter_longname": "EFX Grab Cache (CC 19)",
                        "parameter_shortname": "Grab",
                        "parameter_type": 2,
                        "parameter_enum": ["Off", "On"],
                    }
                },
            },
        ),
        _box(
            "obj_grab_scale",
            "newobj",
            "* 127",
            numinlets=2,
            numoutlets=1,
            outlettype=["int"],
            patching_rect=[340.0, 130.0, 44.0, 22.0],
        ),
        _box(
            "obj_midiin",
            "newobj",
            "midiin",
            numinlets=1,
            numoutlets=1,
            outlettype=["int"],
            patching_rect=[460.0, 20.0, 50.0, 22.0],
        ),
        _box(
            "obj_midiout",
            "newobj",
            "midiout",
            numinlets=1,
            numoutlets=0,
            outlettype=[],
            patching_rect=[460.0, 290.0, 55.0, 22.0],
        ),
        _box(
            "obj_ctl_sel",
            "newobj",
            f"ctlout {FX_CC_SELECT} 1",
            numinlets=3,
            numoutlets=0,
            outlettype=[],
            patching_rect=[140.0, 290.0, 75.0, 22.0],
        ),
        _box(
            "obj_ctl_grab",
            "newobj",
            f"ctlout {FX_CC_GRAB} 1",
            numinlets=3,
            numoutlets=0,
            outlettype=[],
            patching_rect=[340.0, 290.0, 75.0, 22.0],
        ),
    ]
    lines: list[dict[str, Any]] = [
        _line("obj_tab", 0, "obj_ch_add", 0),
        _line("obj_ch_add", 0, "obj_ctl_sel", 2),
        _line("obj_ch_add", 0, "obj_ctl_grab", 2),
        _line("obj_mfx_menu", 0, "obj_ctl_sel", 0),
        _line("obj_ifx_menu", 0, "obj_ctl_sel", 0),
        _line("obj_grab", 0, "obj_grab_scale", 0),
        _line("obj_grab_scale", 0, "obj_ctl_grab", 0),
        _line("obj_midiin", 0, "obj_midiout", 0),
    ]

    ctrl_defs = [
        (1, FX_CC_CTRL1, "CTRL1", "Page 1 Knob 1 (CC 16)"),
        (2, FX_CC_CTRL2, "CTRL2", "Page 1 Knob 2 (CC 17)"),
        (3, FX_CC_CTRL3, "CTRL3", "Page 1 Knob 3 (CC 18)"),
        (4, FX_CC_CTRL4, "CTRL4", "Page 2 Knob 1 (CC 80)"),
        (5, FX_CC_CTRL5, "CTRL5", "Page 2 Knob 2 (CC 81)"),
        (6, FX_CC_CTRL6, "CTRL6", "Page 2 Knob 3 (CC 82)"),
    ]
    for idx, cc_num, shortname, longname in ctrl_defs:
        x = 12.0 + (idx - 1) * 56.0
        dial_id = f"obj_ctrl_{idx}"
        ctl_id = f"obj_ctl_{idx}"
        boxes.append(_live_dial_box(dial_id, shortname, longname, x=x, y=76.0))
        boxes.append(
            _box(
                ctl_id,
                "newobj",
                f"ctlout {cc_num} 1",
                numinlets=3,
                numoutlets=0,
                outlettype=[],
                patching_rect=[x, 260.0, 62.0, 22.0],
            )
        )
        lines.append(_line(dial_id, 0, ctl_id, 0))
        lines.append(_line("obj_ch_add", 0, ctl_id, 2))

    # Metadata marker noting fixed SP-404MKII bus channel mapping
    boxes.append(
        _box(
            "obj_meta_comment",
            "comment",
            f"Fixed Wire Channels {BUS_WIRE_CHANNELS} (User Ch 1-5) | CC 83 Select | CC 16-18,80-82 CTRL",
            numinlets=1,
            numoutlets=0,
            outlettype=[],
            patching_rect=[12.0, 330.0, 480.0, 20.0],
            presentation_rect=[12.0, 134.0, 460.0, 20.0],
        )
    )
    return _wrap_patcher("Open404_Bus_Recall", boxes, lines, device_width=490, device_height=165)


def build_pattern_launcher_maxpat() -> dict[str, Any]:
    """Build Open404_Pattern_Launcher.maxpat: Bank A-J / Pattern 1-16 launcher."""
    boxes: list[dict[str, Any]] = [
        _box(
            "obj_bank",
            "live.tab",
            numinlets=1,
            numoutlets=3,
            outlettype=["", "", "float"],
            patching_rect=[20.0, 40.0, 260.0, 24.0],
            presentation_rect=[12.0, 12.0, 280.0, 24.0],
            extra={
                "parameter_enable": 1,
                "varname": "PatternBank",
                "saved_attribute_attributes": {
                    "valueof": {
                        "parameter_longname": "Pattern Bank (A-J)",
                        "parameter_shortname": "Bank",
                        "parameter_type": 2,
                        "parameter_enum": list(BANK_NAMES),
                        "parameter_initial_enable": 1,
                        "parameter_initial": [0],
                    }
                },
            },
        ),
        _box(
            "obj_ptn",
            "live.menu",
            numinlets=1,
            numoutlets=3,
            outlettype=["", "", "float"],
            patching_rect=[20.0, 80.0, 120.0, 22.0],
            presentation_rect=[12.0, 46.0, 110.0, 22.0],
            extra={
                "parameter_enable": 1,
                "varname": "PatternIndex",
                "saved_attribute_attributes": {
                    "valueof": {
                        "parameter_longname": "Pattern Number (1-16)",
                        "parameter_shortname": "Pattern",
                        "parameter_type": 2,
                        "parameter_enum": [f"PTN {i + 1:02d}" for i in range(PADS_PER_BANK)],
                        "parameter_initial_enable": 1,
                        "parameter_initial": [0],
                    }
                },
            },
        ),
        _box(
            "obj_mode_toggle",
            "live.text",
            numinlets=1,
            numoutlets=2,
            outlettype=["", ""],
            patching_rect=[160.0, 80.0, 110.0, 22.0],
            presentation_rect=[132.0, 46.0, 110.0, 22.0],
            extra={
                "parameter_enable": 1,
                "text": "Send PC",
                "texton": "Send Note",
                "varname": "LaunchProtocol",
                "saved_attribute_attributes": {
                    "valueof": {
                        "parameter_longname": "Launch Protocol (PC vs Note)",
                        "parameter_shortname": "Mode",
                        "parameter_type": 2,
                        "parameter_enum": ["ProgramChange", "NoteTrigger"],
                    }
                },
            },
        ),
        _box(
            "obj_fire",
            "live.button",
            numinlets=1,
            numoutlets=1,
            outlettype=[""],
            patching_rect=[290.0, 40.0, 32.0, 32.0],
            presentation_rect=[256.0, 42.0, 32.0, 32.0],
            extra={"parameter_enable": 1, "varname": "FirePattern"},
        ),
        _box(
            "obj_bank_mul",
            "newobj",
            "* 16",
            numinlets=2,
            numoutlets=1,
            outlettype=["int"],
            patching_rect=[20.0, 130.0, 40.0, 22.0],
        ),
        _box(
            "obj_sum",
            "newobj",
            "+ 0",
            numinlets=2,
            numoutlets=1,
            outlettype=["int"],
            patching_rect=[20.0, 165.0, 40.0, 22.0],
        ),
        _box(
            "obj_pgmout",
            "newobj",
            "pgmout 1",
            numinlets=2,
            numoutlets=0,
            outlettype=[],
            patching_rect=[20.0, 210.0, 62.0, 22.0],
        ),
        _box(
            "obj_makenote",
            "newobj",
            "makenote 100 120",
            numinlets=3,
            numoutlets=2,
            outlettype=["float", "float"],
            patching_rect=[120.0, 210.0, 110.0, 22.0],
        ),
        _box(
            "obj_noteout",
            "newobj",
            "noteout 1",
            numinlets=3,
            numoutlets=0,
            outlettype=[],
            patching_rect=[120.0, 248.0, 68.0, 22.0],
        ),
        _box(
            "obj_comment",
            "comment",
            "Dummy-clip Bank A-J / Pattern 1-16 Program Change & Note launcher",
            numinlets=1,
            numoutlets=0,
            outlettype=[],
            patching_rect=[12.0, 285.0, 380.0, 20.0],
            presentation_rect=[12.0, 82.0, 310.0, 20.0],
        ),
    ]
    lines: list[dict[str, Any]] = [
        _line("obj_bank", 0, "obj_bank_mul", 0),
        _line("obj_bank_mul", 0, "obj_sum", 0),
        _line("obj_ptn", 0, "obj_sum", 1),
        _line("obj_sum", 0, "obj_pgmout", 0),
        _line("obj_sum", 0, "obj_makenote", 0),
        _line("obj_fire", 0, "obj_sum", 0),
        _line("obj_makenote", 0, "obj_noteout", 0),
        _line("obj_makenote", 1, "obj_noteout", 1),
    ]
    return _wrap_patcher("Open404_Pattern_Launcher", boxes, lines, device_width=340, device_height=115)


def build_audio_insert_maxpat() -> dict[str, Any]:
    """Build Open404_Audio_Insert.maxpat: Latency-compensated FX Bus send/return helper."""
    boxes: list[dict[str, Any]] = [
        _box(
            "obj_plugin",
            "newobj",
            "plugin~",
            numinlets=2,
            numoutlets=2,
            outlettype=["signal", "signal"],
            patching_rect=[20.0, 20.0, 60.0, 22.0],
        ),
        _box(
            "obj_plugout",
            "newobj",
            "plugout~",
            numinlets=2,
            numoutlets=2,
            outlettype=["signal", "signal"],
            patching_rect=[20.0, 240.0, 60.0, 22.0],
        ),
        _box(
            "obj_delay_l",
            "newobj",
            "delay~ 4800 0",
            numinlets=2,
            numoutlets=1,
            outlettype=["signal"],
            patching_rect=[120.0, 120.0, 88.0, 22.0],
        ),
        _box(
            "obj_delay_r",
            "newobj",
            "delay~ 4800 0",
            numinlets=2,
            numoutlets=1,
            outlettype=["signal"],
            patching_rect=[220.0, 120.0, 88.0, 22.0],
        ),
        _box(
            "obj_latency_ms",
            "live.numbox",
            numinlets=1,
            numoutlets=2,
            outlettype=["", "float"],
            patching_rect=[120.0, 60.0, 72.0, 20.0],
            presentation_rect=[12.0, 20.0, 76.0, 20.0],
            extra={
                "parameter_enable": 1,
                "varname": "LatencyMs",
                "saved_attribute_attributes": {
                    "valueof": {
                        "parameter_longname": "Hardware Insert Latency (ms)",
                        "parameter_shortname": "Latency",
                        "parameter_type": 0,
                        "parameter_mmin": 0.0,
                        "parameter_mmax": 100.0,
                        "parameter_initial_enable": 1,
                        "parameter_initial": [4.0],
                        "parameter_unitstyle": 2,
                    }
                },
            },
        ),
        _box(
            "obj_mstosamps",
            "newobj",
            "mstosamps~",
            numinlets=1,
            numoutlets=2,
            outlettype=["signal", "float"],
            patching_rect=[120.0, 90.0, 78.0, 22.0],
        ),
        _box(
            "obj_gain",
            "live.gain~",
            numinlets=2,
            numoutlets=5,
            outlettype=["signal", "signal", "", "float", "list"],
            patching_rect=[20.0, 155.0, 50.0, 72.0],
            presentation_rect=[106.0, 12.0, 48.0, 92.0],
            extra={
                "parameter_enable": 1,
                "varname": "ReturnGain",
                "saved_attribute_attributes": {
                    "valueof": {
                        "parameter_longname": "Hardware Return Gain",
                        "parameter_shortname": "Return",
                        "parameter_type": 0,
                        "parameter_mmin": -70.0,
                        "parameter_mmax": 6.0,
                        "parameter_unitstyle": 4,
                    }
                },
            },
        ),
        _box(
            "obj_drywet",
            "_dummy",
            None,
        ),
    ]
    # Replace placeholder entry with real Dry/Wet live.dial
    boxes[-1] = _live_dial_box(
        "obj_drywet",
        "DryWet",
        "Hardware FX Dry/Wet Mix",
        x=166.0,
        y=20.0,
        default_val=100.0,
        val_max=100.0,
        unitstyle=5,
    )
    boxes.append(
        _box(
            "obj_bypass",
            "live.text",
            numinlets=1,
            numoutlets=2,
            outlettype=["", ""],
            patching_rect=[220.0, 60.0, 76.0, 22.0],
            presentation_rect=[12.0, 56.0, 76.0, 22.0],
            extra={
                "parameter_enable": 1,
                "text": "Active",
                "texton": "Bypass",
                "varname": "InsertBypass",
                "saved_attribute_attributes": {
                    "valueof": {
                        "parameter_longname": "Insert Bypass",
                        "parameter_shortname": "Bypass",
                        "parameter_type": 2,
                        "parameter_enum": ["Active", "Bypass"],
                    }
                },
            },
        )
    )
    lines: list[dict[str, Any]] = [
        _line("obj_plugin", 0, "obj_delay_l", 0),
        _line("obj_plugin", 1, "obj_delay_r", 0),
        _line("obj_latency_ms", 0, "obj_mstosamps", 0),
        _line("obj_mstosamps", 1, "obj_delay_l", 1),
        _line("obj_mstosamps", 1, "obj_delay_r", 1),
        _line("obj_delay_l", 0, "obj_gain", 0),
        _line("obj_delay_r", 0, "obj_gain", 1),
        _line("obj_gain", 0, "obj_plugout", 0),
        _line("obj_gain", 1, "obj_plugout", 1),
    ]
    return _wrap_patcher("Open404_Audio_Insert", boxes, lines, device_width=240, device_height=115)


def pack_amxd(
    patcher_dict: dict[str, Any],
    *,
    device_type: str = AMXD_DEVICE_MIDI,
    meta_version: int = AMXD_META_VERSION,
) -> bytes:
    """Pack a .maxpat JSON dict into a valid binary .amxd container.

    Layout:
      - 'ampf' + uint32 LE (4) + 4-byte device type ('mmmm', 'aaaa', 'iiii')
      - 'meta' + uint32 LE (4) + uint32 LE version
      - 'ptch' + uint32 LE len(payload) + UTF-8 JSON + b'\\n\\x00'
    """
    if device_type not in (AMXD_DEVICE_MIDI, AMXD_DEVICE_AUDIO, AMXD_DEVICE_INSTRUMENT):
        raise ValueError(f"Unsupported .amxd device_type: {device_type!r}")
    payload = json.dumps(patcher_dict, indent=2).encode("utf-8") + b"\n\x00"
    ampf = struct.pack("<4sI4s", b"ampf", 4, device_type.encode("ascii"))
    meta = struct.pack("<4sII", b"meta", 4, meta_version)
    ptch = struct.pack("<4sI", b"ptch", len(payload)) + payload
    return ampf + meta + ptch


def unpack_amxd(data: bytes) -> tuple[str, int, dict[str, Any]]:
    """Unpack a binary .amxd container into (device_type, meta_version, patcher_dict)."""
    if len(data) < 32:
        raise ValueError(f".amxd buffer too short ({len(data)} bytes)")
    ampf_tag, ampf_len, device_type_bytes = struct.unpack_from("<4sI4s", data, 0)
    if ampf_tag != b"ampf" or ampf_len != 4:
        raise ValueError(f"Invalid ampf chunk: tag={ampf_tag!r}, len={ampf_len}")
    meta_tag, meta_len, meta_version = struct.unpack_from("<4sII", data, 12)
    if meta_tag != b"meta" or meta_len != 4:
        raise ValueError(f"Invalid meta chunk: tag={meta_tag!r}, len={meta_len}")
    ptch_tag, ptch_len = struct.unpack_from("<4sI", data, 24)
    if ptch_tag != b"ptch":
        raise ValueError(f"Invalid ptch chunk tag: {ptch_tag!r}")
    payload = data[32 : 32 + ptch_len]
    if len(payload) != ptch_len:
        raise ValueError("Truncated .amxd ptch payload")
    text = payload.rstrip(b"\x00").decode("utf-8")
    return device_type_bytes.decode("ascii"), meta_version, json.loads(text)


def build_all_m4l_devices(
    output_dir: Path,
    *,
    dry_run: bool = True,
    confirm: bool = False,
) -> list[Path]:
    """Generate all 3 .maxpat source files and compiled .amxd binary containers."""
    specs = [
        ("Open404_Bus_Recall", build_bus_recall_maxpat(), AMXD_DEVICE_MIDI),
        ("Open404_Pattern_Launcher", build_pattern_launcher_maxpat(), AMXD_DEVICE_MIDI),
        ("Open404_Audio_Insert", build_audio_insert_maxpat(), AMXD_DEVICE_AUDIO),
    ]
    planned: list[Path] = []
    for base_name, patcher, dev_type in specs:
        maxpat_path = output_dir / f"{base_name}.maxpat"
        amxd_path = output_dir / f"{base_name}.amxd"
        planned.extend([maxpat_path, amxd_path])
        if dry_run or not confirm:
            continue
        output_dir.mkdir(parents=True, exist_ok=True)
        create_timestamped_backup(maxpat_path)
        maxpat_path.write_text(json.dumps(patcher, indent=2) + "\n", encoding="utf-8")
        create_timestamped_backup(amxd_path)
        amxd_path.write_bytes(pack_amxd(patcher, device_type=dev_type))
    return planned
