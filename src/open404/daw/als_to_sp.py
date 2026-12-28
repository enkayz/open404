"""Ableton Live .als -> SP-404MKII ready-to-load PROJECT_nn converter."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import xml.etree.ElementTree as ET

from open404.core.constants import (
    DEFAULT_MONO_THRESHOLD_DB,
    NUM_BANKS,
    PADS_PER_BANK,
    TICKS_PER_BAR_4_4,
    TOTAL_PADS,
    pad_slot_index,
)
from open404.core.dsp_resample import (
    decode_audio_file,
    rescale_frame_index,
    sanitize_audio_for_sp404,
)
from open404.core.models import (
    BusRoute,
    LoopMode,
    PadEnvelope,
    PatternEvent,
    PatternSlot,
    SPProject,
)
from open404.daw.als_schema import (
    decode_branch_midi_note,
    get_als_tempo,
    parse_midi_clip_events,
    quantize_tick,
    read_als_xml,
)
from open404.formats.pict_bmp import render_project_boot_bmp
from open404.formats.sdcard import SDWriteReport, build_sp_project_dir


@dataclass(slots=True)
class AlsToSPReport:
    """Summary of planned or executed Ableton .als -> SP-404MKII conversion."""

    project_dir: Path
    als_path: Path
    tempo_bpm: float
    samples_imported: int
    mono_collapsed: int
    patterns_compiled: int
    sd_report: SDWriteReport
    warnings: list[str] = field(default_factory=list)


def _resolve_sample_path(file_ref: ET.Element | None, project_root: Path) -> Path | None:
    if file_ref is None:
        return None
    rel_el = file_ref.find("RelativePath")
    abs_el = file_ref.find("Path")
    candidates: list[Path] = []
    if rel_el is not None and rel_el.get("Value"):
        candidates.append(project_root / rel_el.attrib["Value"])
    if abs_el is not None and abs_el.get("Value"):
        candidates.append(Path(abs_el.attrib["Value"]))
    for cand in candidates:
        if cand.exists() and cand.is_file():
            return cand
    return None


def _read_simpler_fields(branch: ET.Element) -> dict[str, int | bool | str]:
    meta = branch.find("Open404PadMeta")
    simpler = branch.find("DeviceChain/DeviceChain/Devices/OriginalSimpler")
    if simpler is None:
        simpler = branch.find(".//OriginalSimpler")
    choke_el = branch.find("ChokeGroup")
    mute_group = int(choke_el.get("Value", "0")) if choke_el is not None else 0
    mute_group = max(0, min(10, mute_group))

    name_el = branch.find("Name")
    pad_name = (name_el.get("Value", "") if name_el is not None else "")[:16]

    start_frame = 0
    end_frame = 0
    loop_frame = 0
    loop_on = False
    gate = False
    pitch_semi = 0
    fine_cents = 0
    attack = 0
    hold = 127
    release = 0
    vinyl_mode = True
    bpm_sync = False

    if simpler is not None:
        def _int_tag(tag: str, default: int = 0) -> int:
            el = simpler.find(tag)
            if el is None:
                return default
            return int(round(float(el.get("Value", str(default)))))

        start_frame = max(0, _int_tag("SampleStart", 0))
        end_frame = max(0, _int_tag("SampleEnd", 0))
        loop_frame = max(0, _int_tag("LoopStart", 0))
        loop_el = simpler.find("LoopOn")
        loop_on = loop_el is not None and loop_el.get("Value", "false").lower() == "true"
        pm_el = simpler.find("PlaybackMode")
        gate = pm_el is not None and pm_el.get("Value", "Trigger").lower() == "gate"
        pitch_semi = max(-128, min(127, _int_tag("TransposeKey", 0)))
        fine_cents = max(-128, min(127, _int_tag("TransposeFine", 0)))
        attack = max(0, min(127, _int_tag("VolumeAndPan/Envelope/AttackTime", 0)))
        hold = max(0, min(127, _int_tag("VolumeAndPan/Envelope/HoldTime", 127)))
        release = max(0, min(127, _int_tag("VolumeAndPan/Envelope/ReleaseTime", 0)))
        warp_el = simpler.find("Warp/IsWarped")
        is_warped = warp_el is not None and warp_el.get("Value", "false").lower() == "true"
        if is_warped:
            vinyl_mode = False
            bpm_sync = True

    loop_mode = LoopMode.FORWARD if loop_on else LoopMode.OFF
    reverse = False
    bus_route = BusRoute.DRY
    volume = 100
    pan = 64

    if meta is not None:
        if meta.get("LoopMode") is not None:
            lm_val = int(meta.attrib["LoopMode"])
            loop_mode = LoopMode(lm_val) if lm_val in (0, 1, 2) else loop_mode
        if meta.get("Reverse") is not None:
            reverse = meta.attrib["Reverse"].lower() == "true"
        if meta.get("BusRoute") is not None:
            br_val = int(meta.attrib["BusRoute"])
            bus_route = BusRoute(br_val) if br_val in (0, 1, 2) else BusRoute.DRY
        if meta.get("Volume") is not None:
            volume = max(0, min(127, int(meta.attrib["Volume"])))
        if meta.get("Pan") is not None:
            pan = max(0, min(127, int(meta.attrib["Pan"])))
        if meta.get("Hold") is not None:
            hold = max(0, min(127, int(meta.attrib["Hold"])))
        if meta.get("VinylMode") is not None:
            vinyl_mode = meta.attrib["VinylMode"].lower() == "true"
        if meta.get("BpmSync") is not None:
            bpm_sync = meta.attrib["BpmSync"].lower() == "true"

    return {
        "name": pad_name,
        "start_frame": start_frame,
        "end_frame": end_frame,
        "loop_frame": loop_frame,
        "loop_mode": int(loop_mode),
        "gate": gate,
        "reverse": reverse,
        "pitch_semi": pitch_semi,
        "fine_cents": fine_cents,
        "attack": attack,
        "hold": hold,
        "release": release,
        "mute_group": mute_group,
        "bus_route": int(bus_route),
        "volume": volume,
        "pan": pan,
        "vinyl_mode": vinyl_mode,
        "bpm_sync": bpm_sync,
    }


def _import_audio_into_pad(
    project: SPProject,
    slot_idx: int,
    sample_path: Path,
    params: dict[str, int | bool | str],
    *,
    auto_mono: bool,
    mono_threshold_db: float,
    normalize: bool,
) -> bool:
    decoded = decode_audio_file(sample_path)
    sanitized = sanitize_audio_for_sp404(
        decoded,
        auto_mono=auto_mono,
        mono_threshold_db=mono_threshold_db,
        normalize=normalize,
    )
    pad = project.pads[slot_idx]
    pad.populated = True
    pad.name = str(params["name"] or sample_path.stem)[:16]
    pad.sample_rate = sanitized.sample_rate
    pad.channels = sanitized.channels
    pad.raw_pcm = sanitized.pcm_bytes
    pad.bpm_hundredths = project.bpm_hundredths

    src_start = int(params["start_frame"])
    src_end = int(params["end_frame"])
    src_loop = int(params["loop_frame"])
    pad.start_frame = min(
        sanitized.num_frames,
        rescale_frame_index(src_start, decoded.sample_rate),
    )
    pad.end_frame = (
        min(sanitized.num_frames, rescale_frame_index(src_end, decoded.sample_rate))
        if src_end > 0
        else sanitized.num_frames
    )
    pad.loop_frame = (
        min(pad.end_frame, rescale_frame_index(src_loop, decoded.sample_rate))
        if src_loop > 0
        else (sanitized.loop_start or 0)
    )
    pad.gate = bool(params["gate"])
    pad.loop_mode = LoopMode(int(params["loop_mode"]))
    pad.reverse = bool(params["reverse"])
    pad.pitch_semitones = int(params["pitch_semi"])
    pad.fine_cents = int(params["fine_cents"])
    pad.mute_group = int(params["mute_group"])
    pad.bus_route = BusRoute(int(params["bus_route"]))
    pad.volume = int(params["volume"])
    pad.pan = int(params["pan"])
    pad.vinyl_mode = bool(params["vinyl_mode"])
    pad.bpm_sync = bool(params["bpm_sync"])
    pad.envelope = PadEnvelope(
        attack=int(params["attack"]),
        hold=int(params["hold"]),
        release=int(params["release"]),
    )
    return sanitized.collapsed_to_mono


def convert_als_to_sp_project(
    als_path: Path,
    output_dir: Path,
    *,
    project_number: int = 1,
    existing_padconf: bytes | None = None,
    auto_mono: bool = True,
    mono_threshold_db: float = DEFAULT_MONO_THRESHOLD_DB,
    normalize: bool = False,
    quantize_grid_ticks: int | None = None,
    write_import_mirror: bool = False,
    boot_date_str: str | None = None,
    dry_run: bool = True,
    confirm: bool = False,
) -> AlsToSPReport:
    """Convert an Ableton Live .als Set into a ready-to-load SP-404MKII PROJECT_nn."""
    tree = read_als_xml(als_path)
    root = tree.getroot()
    assert root is not None
    tempo = get_als_tempo(root, default=120.0)
    project_root = als_path.parent
    set_name = als_path.stem[:16]
    project = SPProject.create_empty(project_number=project_number, name=set_name, bpm=tempo)

    warnings: list[str] = []
    samples_imported = 0
    mono_collapsed = 0
    track_note_maps: list[tuple[ET.Element, dict[int, int]]] = []

    tracks_el = root.find("LiveSet/Tracks")
    midi_tracks = tracks_el.findall("MidiTrack") if tracks_el is not None else []
    drum_tracks = [
        tr for tr in midi_tracks if tr.find(".//DrumGroupDevice") is not None
    ][:NUM_BANKS]

    if drum_tracks:
        for t_idx, track in enumerate(drum_tracks):
            t_meta = track.find("Open404TrackMeta")
            is_single_rack = t_meta is not None and t_meta.get("Role") == "single_rack"
            bank_idx = (
                int(t_meta.get("BankIndex", str(t_idx)))
                if t_meta is not None
                else t_idx
            )
            note_to_slot: dict[int, int] = {}
            rack = track.find(".//DrumGroupDevice")
            assert rack is not None
            for branch in rack.findall("Branches/DrumBranch"):
                meta = branch.find("Open404PadMeta")
                midi_note = decode_branch_midi_note(branch)
                if meta is not None and meta.get("SlotIndex") is not None:
                    slot_idx = int(meta.attrib["SlotIndex"])
                elif is_single_rack:
                    slot_idx = midi_note
                else:
                    pad_idx = midi_note - 36
                    if not (0 <= pad_idx < PADS_PER_BANK):
                        continue
                    slot_idx = pad_slot_index(bank_idx, pad_idx)
                if not (0 <= slot_idx < TOTAL_PADS):
                    continue
                note_to_slot[midi_note] = slot_idx
                file_ref = branch.find(".//SampleRef/FileRef")
                sample_path = _resolve_sample_path(file_ref, project_root)
                if sample_path is None:
                    continue
                params = _read_simpler_fields(branch)
                collapsed = _import_audio_into_pad(
                    project,
                    slot_idx,
                    sample_path,
                    params,
                    auto_mono=auto_mono,
                    mono_threshold_db=mono_threshold_db,
                    normalize=normalize,
                )
                samples_imported += 1
                if collapsed:
                    mono_collapsed += 1
            track_note_maps.append((track, note_to_slot))
    else:
        # Fallback: slice Session <AudioClip> slots sequentially across Banks A-J
        audio_tracks = tracks_el.findall("AudioTrack") if tracks_el is not None else []
        next_slot = 0
        for track in audio_tracks:
            for clip in track.findall(".//ClipSlotList/ClipSlot/ClipSlot/Value/AudioClip"):
                if next_slot >= TOTAL_PADS:
                    break
                sample_path = _resolve_sample_path(clip.find(".//SampleRef/FileRef"), project_root)
                if sample_path is None:
                    continue
                name_el = clip.find("Name")
                c_name = name_el.get("Value", sample_path.stem) if name_el is not None else sample_path.stem
                collapsed = _import_audio_into_pad(
                    project,
                    next_slot,
                    sample_path,
                    {
                        "name": c_name,
                        "start_frame": 0,
                        "end_frame": 0,
                        "loop_frame": 0,
                        "loop_mode": int(LoopMode.OFF),
                        "gate": False,
                        "reverse": False,
                        "pitch_semi": 0,
                        "fine_cents": 0,
                        "attack": 0,
                        "hold": 127,
                        "release": 0,
                        "mute_group": 0,
                        "bus_route": int(BusRoute.DRY),
                        "volume": 100,
                        "pan": 64,
                        "vinyl_mode": True,
                        "bpm_sync": False,
                    },
                    auto_mono=auto_mono,
                    mono_threshold_db=mono_threshold_db,
                    normalize=normalize,
                )
                samples_imported += 1
                if collapsed:
                    mono_collapsed += 1
                next_slot += 1

    # Gather FX Bus track clip slots if present
    fx_tracks = [
        tr
        for tr in midi_tracks
        if (
            (tr.find("Open404TrackMeta") is not None and tr.find("Open404TrackMeta").get("Role") == "fx_bus")  # type: ignore[union-attr]
            or ((tr.find("Name/EffectiveName") is not None) and tr.find("Name/EffectiveName").get("Value") == "SP-404 FX Bus")  # type: ignore[union-attr]
        )
    ]
    all_tracks_for_scenes = list(track_note_maps) + [(tr, {}) for tr in fx_tracks]

    # Compile aligned Session scenes -> PatternSlot entries
    scene_events: dict[int, tuple[float, list[PatternEvent]]] = {}
    for track, note_to_slot in all_tracks_for_scenes:
        for cs in track.findall("DeviceChain/MainSequencer/ClipSlotList/ClipSlot"):
            scene_idx = int(cs.get("Id", "0"))
            clip_el = cs.find("ClipSlot/Value/MidiClip")
            if clip_el is None:
                continue
            p_meta = clip_el.find("Open404PatternMeta")
            p_slot = int(p_meta.get("SlotIndex", str(scene_idx))) if p_meta is not None else scene_idx
            if not (0 <= p_slot < TOTAL_PADS):
                continue
            len_beats, parsed = parse_midi_clip_events(clip_el, note_to_slot=note_to_slot)
            if not parsed:
                continue
            cur_len, cur_events = scene_events.get(p_slot, (len_beats, []))
            for ev in parsed:
                if quantize_grid_ticks is not None:
                    ev.tick = quantize_tick(ev.tick, quantize_grid_ticks)
                cur_events.append(ev)
            scene_events[p_slot] = (max(cur_len, len_beats), cur_events)

    for p_slot, (len_beats, events) in sorted(scene_events.items()):
        bars = max(1, min(64, int((len_beats + 3.999) // 4)))
        events.sort(key=lambda ev: (ev.tick, 0 if ev.is_note_event else 1))
        project.patterns[p_slot] = PatternSlot(
            slot_index=p_slot,
            bars=bars,
            bpm_hundredths=project.bpm_hundredths,
            loop_start_tick=0,
            loop_end_tick=bars * TICKS_PER_BAR_4_4,
            events=events,
        )

    date_str = boot_date_str or datetime.now(timezone.utc).strftime("%Y%m%d")
    boot_bmp = render_project_boot_bmp(
        set_name=als_path.stem,
        bpm=tempo,
        date_str=date_str,
        populated_banks=project.populated_banks,
    )
    target_project_dir = output_dir / project.dirname
    sd_report = build_sp_project_dir(
        project,
        target_project_dir,
        existing_padconf=existing_padconf,
        dry_run=dry_run,
        confirm=confirm,
        write_import_wav_mirror=write_import_mirror,
        raw_bmp=boot_bmp,
    )
    return AlsToSPReport(
        project_dir=target_project_dir,
        als_path=als_path,
        tempo_bpm=tempo,
        samples_imported=samples_imported,
        mono_collapsed=mono_collapsed,
        patterns_compiled=len(project.patterns),
        sd_report=sd_report,
        warnings=warnings,
    )
