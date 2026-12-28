"""SP-404MKII PROJECT_nn -> Self-contained Ableton Live Project Folder converter."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import xml.etree.ElementTree as ET

from open404.core.constants import (
    BANK_NAMES,
    NUM_BANKS,
    PADS_PER_BANK,
    PPQN,
    pad_label,
    split_slot_index,
)
from open404.core.models import MidiMode, SPProject
from open404.daw.als_schema import (
    build_base_als_tree,
    create_fx_bus_automation_track,
    create_midi_track_with_drum_rack,
    encode_clip_slot_xml,
    encode_drum_branch_xml,
    encode_midi_clip_xml,
    ensure_scenes,
    finalize_pointee_id,
    pattern_slot_length_beats,
    write_als_xml,
)
from open404.formats.padconf import create_timestamped_backup
from open404.formats.pattern import save_pattern_smf
from open404.formats.sdcard import load_sp_project, sanitize_sd_filename
from open404.formats.smp import encode_canonical_wav


@dataclass(slots=True)
class SPToAlsReport:
    """Summary of planned or executed SP-404MKII -> Ableton Live conversion."""

    project_folder: Path
    als_path: Path
    dry_run: bool
    single_rack: bool
    samples_exported: int = 0
    patterns_exported: int = 0
    files_planned: list[str] = field(default_factory=list)
    backups_created: list[str] = field(default_factory=list)


def convert_sp_project_to_als(
    project_dir: Path,
    output_dir: Path,
    *,
    set_name: str | None = None,
    template_als: Path | None = None,
    single_rack: bool = False,
    dry_run: bool = True,
    confirm: bool = False,
) -> SPToAlsReport:
    """Convert an SP-404MKII PROJECT_nn folder into a self-contained Ableton Project."""
    project: SPProject = load_sp_project(project_dir)
    clean_name = sanitize_sd_filename(set_name or project.name or project_dir.name)
    project_folder = output_dir / f"{clean_name} Project"
    als_path = project_folder / f"{clean_name}.als"
    samples_root = project_folder / "Samples" / "Imported"
    midi_dir = project_folder / "MIDI_Clips"
    info_dir = project_folder / "Ableton Project Info"

    report = SPToAlsReport(
        project_folder=project_folder,
        als_path=als_path,
        dry_run=dry_run or not confirm,
        single_rack=single_rack,
    )

    tree, alloc = build_base_als_tree(tempo=project.bpm, template_als=template_als)
    root = tree.getroot()
    assert root is not None
    live_set = root.find("LiveSet")
    assert live_set is not None
    tracks_el = live_set.find("Tracks")
    if tracks_el is None:
        tracks_el = ET.SubElement(live_set, "Tracks")

    # Map every populated sample slot to its exported WAV path
    wav_paths: dict[int, tuple[str, Path, bytes]] = {}
    for pad in project.populated_pads:
        if pad.raw_pcm is None:
            continue
        bank_name = BANK_NAMES[pad.bank_index]
        pad_tag = sanitize_sd_filename(pad.name or f"pad{pad.pad_index + 1:02d}")
        bpm_int = int(round(pad.bpm))
        filename = f"{pad.label}_{pad_tag}_{bpm_int}bpm.wav"
        rel_path = f"Samples/Imported/Bank_{bank_name}/{filename}"
        abs_path = project_folder / rel_path
        wav_bytes = encode_canonical_wav(
            pad.raw_pcm,
            channels=pad.channels,
            sample_rate=pad.sample_rate,
            loop_start=pad.loop_frame if pad.loop_enabled else None,
            loop_end=pad.end_frame if pad.loop_enabled else None,
        )
        wav_paths[pad.slot_index] = (rel_path, abs_path, wav_bytes)
        report.files_planned.append(str(abs_path))
        report.samples_exported += 1

    pattern_slots = sorted(project.patterns)
    ensure_scenes(root, max(1, len(pattern_slots)))

    # Build MIDI clip slots per bank and FX Bus automation clip slots
    fx_clip_slots: list[ET.Element] = []
    if single_rack:
        all_branches: list[ET.Element] = []
        for slot_idx in range(128):
            pad = project.pads[slot_idx]
            if not pad.populated and slot_idx not in wav_paths:
                continue
            rel_p, abs_p, _wb = wav_paths.get(
                slot_idx,
                (
                    f"Samples/Imported/Bank_{BANK_NAMES[pad.bank_index]}/{pad.label}.wav",
                    project_folder / f"Samples/Imported/Bank_{BANK_NAMES[pad.bank_index]}/{pad.label}.wav",
                    b"",
                ),
            )
            all_branches.append(
                encode_drum_branch_xml(
                    pad,
                    midi_note=slot_idx,
                    relative_wav_path=rel_p,
                    absolute_wav_path=str(abs_p.resolve()),
                    alloc=alloc,
                )
            )
        rack_clips: list[ET.Element] = []
        for scene_idx, p_slot in enumerate(pattern_slots):
            pat = project.patterns[p_slot]
            note_events = [
                (ev.slot_index, ev.beat, ev.duration_beats, ev.velocity)
                for ev in pat.events
                if ev.is_note_event and ev.slot_index is not None and ev.slot_index < 128
            ]
            clip_el = encode_midi_clip_xml(
                name=f"PTN_{pat.label}",
                length_beats=pattern_slot_length_beats(pat),
                note_events=note_events,
                alloc=alloc,
                slot_index=p_slot,
            )
            rack_clips.append(encode_clip_slot_xml(scene_idx, clip_el))
        create_midi_track_with_drum_rack(
            tracks_el,
            name="SP-404 Master 128",
            branches=all_branches,
            alloc=alloc,
            clip_slots=rack_clips,
            track_meta={"Role": "single_rack"},
        )
    else:
        for bank_idx in range(NUM_BANKS):
            bank_name = BANK_NAMES[bank_idx]
            branches: list[ET.Element] = []
            for pad_idx in range(PADS_PER_BANK):
                slot_idx = bank_idx * PADS_PER_BANK + pad_idx
                pad = project.pads[slot_idx]
                midi_note = 36 + pad_idx  # C1..D#2 per Ableton Drum Rack
                rel_p, abs_p, _wb = wav_paths.get(
                    slot_idx,
                    (
                        f"Samples/Imported/Bank_{bank_name}/{pad.label}.wav",
                        project_folder / f"Samples/Imported/Bank_{bank_name}/{pad.label}.wav",
                        b"",
                    ),
                )
                branches.append(
                    encode_drum_branch_xml(
                        pad,
                        midi_note=midi_note,
                        relative_wav_path=rel_p,
                        absolute_wav_path=str(abs_p.resolve()),
                        alloc=alloc,
                    )
                )

            bank_clip_slots: list[ET.Element] = []
            for scene_idx, p_slot in enumerate(pattern_slots):
                pat = project.patterns[p_slot]
                note_events = []
                for ev in pat.events:
                    if ev.is_note_event and ev.slot_index is not None:
                        ev_bank, ev_pad = split_slot_index(ev.slot_index)
                        if ev_bank == bank_idx:
                            note_events.append((36 + ev_pad, ev.beat, ev.duration_beats, ev.velocity))
                clip_el = (
                    encode_midi_clip_xml(
                        name=f"PTN_{pat.label}_{bank_name}",
                        length_beats=pattern_slot_length_beats(pat),
                        note_events=note_events,
                        alloc=alloc,
                        slot_index=p_slot,
                    )
                    if note_events
                    else None
                )
                bank_clip_slots.append(encode_clip_slot_xml(scene_idx, clip_el))

            create_midi_track_with_drum_rack(
                tracks_el,
                name=f"Bank {bank_name}",
                branches=branches,
                alloc=alloc,
                clip_slots=bank_clip_slots,
                track_meta={"Role": "bank_rack", "BankIndex": str(bank_idx)},
            )

    # Extract Motion Recording CC automation into dedicated SP-404 FX Bus track
    for scene_idx, p_slot in enumerate(pattern_slots):
        pat = project.patterns[p_slot]
        cc_by_bus: dict[tuple[int, int], list[tuple[float, int]]] = {}
        for ev in pat.events:
            if ev.is_motion_cc and ev.bus_channel is not None and ev.cc_number is not None and ev.cc_value is not None:
                cc_by_bus.setdefault((ev.bus_channel, ev.cc_number), []).append((ev.beat, ev.cc_value))
        if cc_by_bus:
            envelopes = [
                (bus_ch, cc_num, pts) for (bus_ch, cc_num), pts in sorted(cc_by_bus.items())
            ]
            fx_clip = encode_midi_clip_xml(
                name=f"FX_{pat.label}",
                length_beats=pattern_slot_length_beats(pat),
                note_events=[],
                alloc=alloc,
                envelopes=envelopes,
                slot_index=p_slot,
            )
            fx_clip_slots.append(encode_clip_slot_xml(scene_idx, fx_clip))
        else:
            fx_clip_slots.append(encode_clip_slot_xml(scene_idx, None))
        report.files_planned.append(str(midi_dir / f"PTN_{pad_label(p_slot)}.mid"))
        report.patterns_exported += 1

    create_fx_bus_automation_track(tracks_el, clip_slots=fx_clip_slots, alloc=alloc)
    finalize_pointee_id(root, alloc)

    report.files_planned.append(str(als_path))
    report.files_planned.append(str(info_dir / "Project8_1.cfg"))

    if dry_run or not confirm:
        return report

    project_folder.mkdir(parents=True, exist_ok=True)
    samples_root.mkdir(parents=True, exist_ok=True)
    midi_dir.mkdir(parents=True, exist_ok=True)
    info_dir.mkdir(parents=True, exist_ok=True)

    for _rel_p, abs_p, wav_bytes in wav_paths.values():
        abs_p.parent.mkdir(parents=True, exist_ok=True)
        bak = create_timestamped_backup(abs_p)
        if bak is not None:
            report.backups_created.append(str(bak))
        abs_p.write_bytes(wav_bytes)

    for p_slot in pattern_slots:
        mid_path = midi_dir / f"PTN_{pad_label(p_slot)}.mid"
        bak = save_pattern_smf(
            mid_path,
            project.patterns[p_slot],
            mode=MidiMode.MODE_B,
            dry_run=False,
            confirm=True,
        )
        if bak is not None:
            report.backups_created.append(str(bak))

    cfg_path = info_dir / "Project8_1.cfg"
    if not cfg_path.exists():
        cfg_path.write_text(f"Open404-Live Project: {clean_name}\nBPM: {project.bpm:.2f}\nPPQN: {PPQN}\n", encoding="utf-8")

    als_bak = write_als_xml(als_path, tree, dry_run=False, confirm=True)
    if als_bak is not None:
        report.backups_created.append(str(als_bak))
    return report
