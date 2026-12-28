"""Clean-room Ableton Live 11/12 .als gzip-XML schema builder and parser helpers."""

from __future__ import annotations

import gzip
from pathlib import Path
import xml.etree.ElementTree as ET

from open404.core.constants import PPQN
from open404.core.models import (
    LoopMode,
    PadSlot,
    PatternEvent,
    PatternSlot,
)
from open404.formats.padconf import create_timestamped_backup

# Minimal, clean-room Live 11/12 compatible XML skeleton for template-seeded mutation.
BASE_ALS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Ableton MajorVersion="5" MinorVersion="12.0_12049" SchemaChangeCount="3" Creator="Open404-Live 1.0" Revision="">
  <LiveSet>
    <NextPointeeId Value="1000" />
    <OverwriteProtectionNumber Value="3072" />
    <LomId Value="0" />
    <Tracks />
    <MainTrack>
      <LomId Value="0" />
      <Name>
        <EffectiveName Value="Main" />
        <UserName Value="" />
      </Name>
      <DeviceChain>
        <Mixer>
          <Tempo>
            <Manual Value="120" />
          </Tempo>
          <TimeSignature>
            <TimeSignatures>
              <RemoteableTimeSignature Id="0">
                <Numerator Value="4" />
                <Denominator Value="4" />
                <Time Value="0" />
              </RemoteableTimeSignature>
            </TimeSignatures>
          </TimeSignature>
        </Mixer>
        <MainSequencer>
          <DeviceChain>
            <Devices />
          </DeviceChain>
        </MainSequencer>
      </DeviceChain>
    </MainTrack>
    <Scenes />
  </LiveSet>
</Ableton>
"""


class PointeeIdAllocator:
    """Monotonic ID allocator synced with <NextPointeeId> in an Ableton XML tree."""

    def __init__(self, start_id: int = 1000) -> None:
        self._next = max(1, start_id)

    def alloc(self) -> str:
        val = self._next
        self._next += 1
        return str(val)

    @property
    def next_id(self) -> int:
        return self._next


def read_als_xml(path: Path) -> ET.ElementTree:
    """Decompress and parse a gzip-compressed Ableton Live .als XML file."""
    with gzip.open(path, "rb") as handle:
        raw = handle.read()
    root = ET.fromstring(raw)
    return ET.ElementTree(root)


def serialize_als_xml(tree: ET.ElementTree) -> bytes:
    """Serialize an XML ElementTree to gzip-compressed UTF-8 .als bytes."""
    root = tree.getroot()
    if root is not None:
        ET.indent(root, space="  ")
    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return gzip.compress(xml_bytes, mtime=0)


def write_als_xml(
    path: Path,
    tree: ET.ElementTree,
    *,
    dry_run: bool = True,
    confirm: bool = False,
) -> Path | None:
    """Safely persist a gzipped .als file with dry_run=True default and .bak backup."""
    if dry_run or not confirm:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = create_timestamped_backup(path)
    path.write_bytes(serialize_als_xml(tree))
    return backup


def build_base_als_tree(
    tempo: float = 120.0,
    template_als: Path | None = None,
) -> tuple[ET.ElementTree, PointeeIdAllocator]:
    """Load a user --template-als or instantiate the bundled clean-room skeleton."""
    if template_als is not None:
        tree = read_als_xml(template_als)
    else:
        tree = ET.ElementTree(ET.fromstring(BASE_ALS_XML))
    root = tree.getroot()
    assert root is not None
    live_set = root.find("LiveSet")
    if live_set is None:
        live_set = ET.SubElement(root, "LiveSet")
    next_id_el = live_set.find("NextPointeeId")
    start_id = int(next_id_el.get("Value", "1000")) if next_id_el is not None else 1000
    alloc = PointeeIdAllocator(start_id)
    set_als_tempo(root, tempo)
    return tree, alloc


def _find_tempo_element(root: ET.Element) -> ET.Element | None:
    for path in (
        "LiveSet/MainTrack/DeviceChain/Mixer/Tempo/Manual",
        "LiveSet/MasterTrack/DeviceChain/Mixer/Tempo/Manual",
        ".//Tempo/Manual",
    ):
        el = root.find(path)
        if el is not None:
            return el
    return None


def get_als_tempo(root: ET.Element, default: float = 120.0) -> float:
    """Read set tempo (BPM) from Live 11 (<MasterTrack>) or Live 12 (<MainTrack>)."""
    el = _find_tempo_element(root)
    if el is None:
        return default
    try:
        return float(el.get("Value", str(default)))
    except ValueError:
        return default


def set_als_tempo(root: ET.Element, tempo: float) -> None:
    """Write set tempo into the XML tree."""
    el = _find_tempo_element(root)
    if el is None:
        live_set = root.find("LiveSet") or ET.SubElement(root, "LiveSet")
        main_tr = live_set.find("MainTrack") or ET.SubElement(live_set, "MainTrack")
        dc = main_tr.find("DeviceChain") or ET.SubElement(main_tr, "DeviceChain")
        mixer = dc.find("Mixer") or ET.SubElement(dc, "Mixer")
        tempo_el = mixer.find("Tempo") or ET.SubElement(mixer, "Tempo")
        el = ET.SubElement(tempo_el, "Manual")
    el.set("Value", f"{tempo:.4f}".rstrip("0").rstrip("."))


def finalize_pointee_id(root: ET.Element, alloc: PointeeIdAllocator) -> None:
    live_set = root.find("LiveSet")
    if live_set is not None:
        el = live_set.find("NextPointeeId")
        if el is None:
            el = ET.SubElement(live_set, "NextPointeeId")
        el.set("Value", str(alloc.next_id))


def ensure_scenes(root: ET.Element, count: int) -> ET.Element:
    live_set = root.find("LiveSet")
    assert live_set is not None
    scenes_el = live_set.find("Scenes")
    if scenes_el is None:
        scenes_el = ET.SubElement(live_set, "Scenes")
    existing = list(scenes_el.findall("Scene"))
    while len(existing) < count:
        idx = len(existing)
        sc = ET.SubElement(scenes_el, "Scene", Id=str(idx))
        ET.SubElement(sc, "Name", Value=f"Scene {idx + 1}")
        existing.append(sc)
    return scenes_el


def encode_drum_branch_xml(
    pad: PadSlot,
    *,
    midi_note: int,
    relative_wav_path: str,
    absolute_wav_path: str,
    alloc: PointeeIdAllocator,
) -> ET.Element:
    """Build a Live 11/12 <DrumBranch> containing an <OriginalSimpler>."""
    branch = ET.Element("DrumBranch", Id=alloc.alloc())
    ET.SubElement(branch, "Name", Value=pad.name or pad.label)
    # Ableton Live stores ReceivingNote inverted as (128 - MIDI note).
    ET.SubElement(branch, "ReceivingNote", Value=str(128 - midi_note))
    ET.SubElement(branch, "SendingNote", Value="60")
    ET.SubElement(branch, "ChokeGroup", Value=str(pad.mute_group))
    ET.SubElement(
        branch,
        "Open404PadMeta",
        SlotIndex=str(pad.slot_index),
        MidiNote=str(midi_note),
        BusRoute=str(int(pad.bus_route)),
        Reverse="true" if pad.reverse else "false",
        BpmHundredths=str(pad.bpm_hundredths),
        Volume=str(pad.volume),
        Pan=str(pad.pan),
        Hold=str(pad.envelope.hold),
        LoopMode=str(int(pad.loop_mode)),
        VinylMode="true" if pad.vinyl_mode else "false",
        BpmSync="true" if pad.bpm_sync else "false",
    )

    dc = ET.SubElement(branch, "DeviceChain")
    mixer = ET.SubElement(dc, "Mixer")
    vol_el = ET.SubElement(mixer, "Volume")
    ET.SubElement(vol_el, "Manual", Value=f"{pad.volume / 100.0:.4f}")
    pan_el = ET.SubElement(mixer, "Pan")
    ET.SubElement(pan_el, "Manual", Value=f"{(pad.pan - 64) / 64.0:.4f}")

    inner_dc = ET.SubElement(dc, "DeviceChain")
    devices = ET.SubElement(inner_dc, "Devices")
    simpler = ET.SubElement(devices, "OriginalSimpler", Id=alloc.alloc())
    ET.SubElement(simpler, "UserName", Value=pad.name or pad.label)

    # Playback mode: Trigger (one-shot) vs Gate
    playback_mode = "Gate" if pad.gate else "Trigger"
    ET.SubElement(simpler, "PlaybackMode", Value=playback_mode)

    player = ET.SubElement(simpler, "Player")
    ms_map = ET.SubElement(player, "MultiSampleMap")
    parts = ET.SubElement(ms_map, "SampleParts")
    part = ET.SubElement(parts, "MultiSamplePart", Id=alloc.alloc(), HasImportedSlicePoints="true")
    ET.SubElement(part, "Name", Value=pad.name or pad.label)
    ET.SubElement(part, "SampleStart", Value=str(pad.start_frame))
    ET.SubElement(part, "SampleEnd", Value=str(pad.end_frame))
    sustain = ET.SubElement(part, "SustainLoop")
    ET.SubElement(sustain, "Start", Value=str(pad.loop_frame))
    ET.SubElement(sustain, "End", Value=str(pad.end_frame))
    ET.SubElement(sustain, "Mode", Value="1" if pad.loop_mode == LoopMode.FORWARD else ("2" if pad.loop_mode == LoopMode.PING_PONG else "0"))
    ET.SubElement(part, "LoopOn", Value="true" if pad.loop_enabled else "false")
    ET.SubElement(part, "LoopStart", Value=str(pad.loop_frame))
    ET.SubElement(part, "RootKey", Value=str(midi_note))

    sample_ref = ET.SubElement(part, "SampleRef")
    file_ref = ET.SubElement(sample_ref, "FileRef")
    ET.SubElement(file_ref, "HasRelativePath", Value="true")
    ET.SubElement(file_ref, "RelativePathType", Value="3")
    ET.SubElement(file_ref, "RelativePath", Value=relative_wav_path)
    ET.SubElement(file_ref, "Path", Value=absolute_wav_path)
    ET.SubElement(file_ref, "Type", Value="1")
    ET.SubElement(sample_ref, "OriginalFileSize", Value=str(len(pad.raw_pcm or b"")))
    ET.SubElement(sample_ref, "SourceContext")

    # Direct convenience tags used by Simpler parameter mapping
    ET.SubElement(simpler, "SampleStart", Value=str(pad.start_frame))
    ET.SubElement(simpler, "SampleEnd", Value=str(pad.end_frame))
    ET.SubElement(simpler, "LoopOn", Value="true" if pad.loop_enabled else "false")
    ET.SubElement(simpler, "LoopStart", Value=str(pad.loop_frame))
    ET.SubElement(simpler, "TransposeKey", Value=str(pad.pitch_semitones))
    ET.SubElement(simpler, "TransposeFine", Value=str(pad.fine_cents))

    warp_enabled = (not pad.vinyl_mode) and pad.bpm_sync
    warp = ET.SubElement(simpler, "Warp")
    ET.SubElement(warp, "IsWarped", Value="true" if warp_enabled else "false")
    ET.SubElement(warp, "WarpMode", Value="4" if warp_enabled else "0")  # 4=Complex, 0=Beats

    vol_env = ET.SubElement(simpler, "VolumeAndPan")
    env = ET.SubElement(vol_env, "Envelope")
    ET.SubElement(env, "AttackTime", Value=str(pad.envelope.attack))
    ET.SubElement(env, "HoldTime", Value=str(pad.envelope.hold))
    ET.SubElement(env, "ReleaseTime", Value=str(pad.envelope.release))
    return branch


def decode_branch_midi_note(branch_el: ET.Element) -> int:
    """Decode MIDI note from explicit Open404 metadata or Ableton's 128 - ReceivingNote."""
    meta = branch_el.find("Open404PadMeta")
    if meta is not None and meta.get("MidiNote") is not None:
        return int(meta.attrib["MidiNote"])
    recv = branch_el.find("ReceivingNote")
    if recv is not None and recv.get("Value") is not None:
        return 128 - int(recv.attrib["Value"])
    return 36


def create_midi_track_with_drum_rack(
    tracks_el: ET.Element,
    *,
    name: str,
    branches: list[ET.Element],
    alloc: PointeeIdAllocator,
    clip_slots: list[ET.Element] | None = None,
    track_meta: dict[str, str] | None = None,
) -> ET.Element:
    """Append a <MidiTrack> hosting a <DrumGroupDevice> and Session View clip slots."""
    track = ET.SubElement(tracks_el, "MidiTrack", Id=alloc.alloc())
    name_el = ET.SubElement(track, "Name")
    ET.SubElement(name_el, "EffectiveName", Value=name)
    ET.SubElement(name_el, "UserName", Value=name)
    if track_meta:
        ET.SubElement(track, "Open404TrackMeta", **track_meta)

    dc = ET.SubElement(track, "DeviceChain")
    main_seq = ET.SubElement(dc, "MainSequencer")
    csl = ET.SubElement(main_seq, "ClipSlotList")
    for slot_el in clip_slots or []:
        csl.append(slot_el)

    inner_dc = ET.SubElement(dc, "DeviceChain")
    devices = ET.SubElement(inner_dc, "Devices")
    drum_rack = ET.SubElement(devices, "DrumGroupDevice", Id=alloc.alloc())
    ET.SubElement(drum_rack, "UserName", Value=f"{name} Rack")
    branches_el = ET.SubElement(drum_rack, "Branches")
    for b in branches:
        branches_el.append(b)
    return track


def encode_clip_slot_xml(
    slot_idx: int,
    clip_el: ET.Element | None,
) -> ET.Element:
    """Wrap an optional <MidiClip> into a Session View <ClipSlot>."""
    cs = ET.Element("ClipSlot", Id=str(slot_idx))
    val = ET.SubElement(cs, "ClipSlot")
    val_holder = ET.SubElement(val, "Value")
    if clip_el is not None:
        val_holder.append(clip_el)
    return cs


def encode_midi_clip_xml(
    *,
    name: str,
    length_beats: float,
    note_events: list[tuple[int, float, float, int]],
    alloc: PointeeIdAllocator,
    envelopes: list[tuple[int, int, list[tuple[float, int]]]] | None = None,
    slot_index: int | None = None,
) -> ET.Element:
    """Build a <MidiClip> with KeyTracks note events and optional CC envelopes.

    note_events items: (midi_note, start_beat, duration_beats, velocity)
    envelopes items: (bus_channel_0_4, cc_number, [(beat, cc_value), ...])
    """
    clip = ET.Element("MidiClip", Id=alloc.alloc(), Time="0")
    ET.SubElement(clip, "Name", Value=name)
    if slot_index is not None:
        ET.SubElement(clip, "Open404PatternMeta", SlotIndex=str(slot_index))
    loop = ET.SubElement(clip, "Loop")
    ET.SubElement(loop, "LoopStart", Value="0")
    ET.SubElement(loop, "LoopEnd", Value=f"{length_beats:.6f}")
    ET.SubElement(loop, "LoopOn", Value="true")
    ET.SubElement(clip, "CurrentEnd", Value=f"{length_beats:.6f}")

    notes_el = ET.SubElement(clip, "Notes")
    key_tracks = ET.SubElement(notes_el, "KeyTracks")
    by_note: dict[int, list[tuple[float, float, int]]] = {}
    for midi_note, start_beat, dur_beat, vel in note_events:
        by_note.setdefault(midi_note, []).append((start_beat, dur_beat, vel))

    for kt_idx, midi_note in enumerate(sorted(by_note)):
        kt = ET.SubElement(key_tracks, "KeyTrack", Id=str(kt_idx))
        kt_notes = ET.SubElement(kt, "Notes")
        for n_idx, (start_beat, dur_beat, vel) in enumerate(sorted(by_note[midi_note])):
            ET.SubElement(
                kt_notes,
                "MidiNoteEvent",
                Time=f"{start_beat:.6f}",
                Duration=f"{max(1.0 / PPQN, dur_beat):.6f}",
                Velocity=str(max(1, min(127, vel))),
                OffVelocity="64",
                IsEnabled="true",
                NoteId=str(n_idx + 1),
            )
        ET.SubElement(kt, "MidiKey", Value=str(midi_note))

    if envelopes:
        envs_el = ET.SubElement(clip, "Envelopes")
        clip_envs = ET.SubElement(envs_el, "Envelopes")
        for env_idx, (bus_ch, cc_num, points) in enumerate(envelopes):
            ce = ET.SubElement(
                clip_envs,
                "ClipEnvelope",
                Id=str(env_idx),
                TargetDevice="Open404_Bus_Recall.amxd",
                BusChannel=str(bus_ch + 1),  # 1-indexed MIDI Ch 1..5
                ControllerNumber=str(cc_num),
            )
            env_target = ET.SubElement(ce, "EnvelopeTarget")
            ET.SubElement(env_target, "PointeeId", Value=alloc.alloc())
            automation = ET.SubElement(ce, "Automation")
            events_el = ET.SubElement(automation, "Events")
            for p_idx, (beat, value) in enumerate(sorted(points)):
                ET.SubElement(
                    events_el,
                    "FloatEvent",
                    Id=str(p_idx),
                    Time=f"{beat:.6f}",
                    Value=str(value),
                )
    return clip


def parse_midi_clip_events(
    clip_el: ET.Element,
    *,
    note_to_slot: dict[int, int],
) -> tuple[float, list[PatternEvent]]:
    """Parse a <MidiClip> back into (length_beats, list[PatternEvent])."""
    loop_end_el = clip_el.find("Loop/LoopEnd")
    cur_end_el = clip_el.find("CurrentEnd")
    length_beats = float(
        (loop_end_el.get("Value") if loop_end_el is not None else None)
        or (cur_end_el.get("Value") if cur_end_el is not None else "8.0")
    )
    events: list[PatternEvent] = []

    for kt in clip_el.findall("Notes/KeyTracks/KeyTrack"):
        midi_key_el = kt.find("MidiKey")
        if midi_key_el is None:
            continue
        midi_key = int(midi_key_el.get("Value", "36"))
        slot_idx = note_to_slot.get(midi_key)
        if slot_idx is None:
            continue
        for ne in kt.findall("Notes/MidiNoteEvent"):
            if ne.get("IsEnabled", "true").lower() == "false":
                continue
            start_beat = float(ne.get("Time", "0"))
            dur_beat = float(ne.get("Duration", "0.25"))
            vel = max(1, min(127, int(round(float(ne.get("Velocity", "100"))))))
            tick = int(round(start_beat * PPQN))
            dur_ticks = max(1, int(round(dur_beat * PPQN)))
            events.append(
                PatternEvent(
                    tick=tick,
                    slot_index=slot_idx,
                    velocity=vel,
                    duration_ticks=dur_ticks,
                )
            )

    for ce in clip_el.findall("Envelopes/Envelopes/ClipEnvelope"):
        bus_ch_1 = int(ce.get("BusChannel", "1"))
        bus_ch = max(0, min(4, bus_ch_1 - 1))
        cc_num = int(ce.get("ControllerNumber", "16"))
        for fe in ce.findall("Automation/Events/FloatEvent"):
            beat = float(fe.get("Time", "0"))
            val = max(0, min(127, int(round(float(fe.get("Value", "0"))))))
            events.append(
                PatternEvent(
                    tick=int(round(beat * PPQN)),
                    bus_channel=bus_ch,
                    cc_number=cc_num,
                    cc_value=val,
                )
            )

    events.sort(key=lambda ev: (ev.tick, 0 if ev.is_note_event else 1))
    return length_beats, events


def create_fx_bus_automation_track(
    tracks_el: ET.Element,
    *,
    clip_slots: list[ET.Element],
    alloc: PointeeIdAllocator,
) -> ET.Element:
    """Create the dedicated 'SP-404 FX Bus' MIDI track targeting Open404_Bus_Recall.amxd."""
    track = ET.SubElement(tracks_el, "MidiTrack", Id=alloc.alloc())
    name_el = ET.SubElement(track, "Name")
    ET.SubElement(name_el, "EffectiveName", Value="SP-404 FX Bus")
    ET.SubElement(name_el, "UserName", Value="SP-404 FX Bus")
    ET.SubElement(track, "Open404TrackMeta", Role="fx_bus")

    dc = ET.SubElement(track, "DeviceChain")
    main_seq = ET.SubElement(dc, "MainSequencer")
    csl = ET.SubElement(main_seq, "ClipSlotList")
    for cs in clip_slots:
        csl.append(cs)

    inner_dc = ET.SubElement(dc, "DeviceChain")
    devices = ET.SubElement(inner_dc, "Devices")
    m4l = ET.SubElement(devices, "MxDeviceMidiEffect", Id=alloc.alloc())
    ET.SubElement(m4l, "UserName", Value="Open404_Bus_Recall.amxd")
    return track


def quantize_tick(tick: int, grid_ticks: int | None) -> int:
    """Snap a tick to the nearest grid multiple when grid_ticks is provided."""
    if not grid_ticks or grid_ticks <= 0:
        return max(0, tick)
    return max(0, int(round(tick / float(grid_ticks))) * grid_ticks)


def pattern_slot_length_beats(pattern: PatternSlot) -> float:
    return pattern.total_ticks / float(PPQN)
