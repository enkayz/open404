"""Tests for Mode A/B routing, FX Bus state, EFX Grab cache, and Open404_MK2 Remote Script."""

from __future__ import annotations

from dataclasses import dataclass, field
import unittest

from Open404_MK2 import (
    MODE_DEVICE_MIXER,
    MODE_DJ_LOOPER,
    MODE_INSTRUMENT,
    MODE_SESSION,
    create_instance,
)
from Open404_MK2.sysex_handshake import build_identity_reply
from open404.core.constants import (
    CHROMATIC_WIRE_CHANNEL,
    FX_CC_CTRL1,
    FX_CC_CTRL2,
    FX_CC_GRAB,
    FX_CC_SELECT,
    TOTAL_PADS,
    VOCODER_WIRE_CHANNEL,
    mode_a_to_pad,
    mode_b_to_pad,
    pad_to_mode_a,
    pad_to_mode_b,
)
from open404.core.models import MidiMode
from open404.transport.midi_driver import InMemoryMidiTransport, SP404MidiEngine


@dataclass
class _ParamStub:
    name: str
    value: float = 0.0
    min: float = 0.0
    max: float = 1.0


@dataclass
class _DeviceStub:
    name: str
    class_name: str = ""
    parameters: list[_ParamStub] = field(default_factory=list)


@dataclass
class _MixerStub:
    volume: _ParamStub = field(default_factory=lambda: _ParamStub("Vol", 0.8))
    panning: _ParamStub = field(default_factory=lambda: _ParamStub("Pan", 0.0, -1.0, 1.0))
    sends: list[_ParamStub] = field(default_factory=lambda: [_ParamStub("Send A", 0.0)])
    crossfader: _ParamStub = field(default_factory=lambda: _ParamStub("XF", 0.0, -1.0, 1.0))


@dataclass
class _TrackViewStub:
    selected_device: _DeviceStub | None = None


@dataclass
class _ClipSlotStub:
    has_clip: bool = True
    is_playing: bool = False
    is_recording: bool = False
    fired: int = 0

    def fire(self) -> None:
        self.fired += 1


@dataclass
class _TrackStub:
    name: str
    devices: list[_DeviceStub] = field(default_factory=list)
    mixer_device: _MixerStub = field(default_factory=_MixerStub)
    clip_slots: list[_ClipSlotStub] = field(default_factory=lambda: [_ClipSlotStub() for _ in range(8)])
    stopped: int = 0

    def __post_init__(self) -> None:
        self.view = _TrackViewStub(selected_device=self.devices[0] if self.devices else None)

    def stop_all_clips(self) -> None:
        self.stopped += 1


@dataclass
class _SceneStub:
    fired: int = 0

    def fire(self) -> None:
        self.fired += 1


class _SongStub:
    def __init__(self, tracks: list[_TrackStub]) -> None:
        self.visible_tracks = tracks
        self.scenes = [_SceneStub() for _ in range(12)]
        self.master_track = _TrackStub("Master")
        self.tempo = 120.0
        self.record_mode = False
        self.session_record = False
        self.undo_count = 0
        self.redo_count = 0
        self.nudge_up = False
        self.nudge_down = False
        self.view = type("SongView", (), {"selected_track": tracks[0]})()

    def undo(self) -> None:
        self.undo_count += 1

    def redo(self) -> None:
        self.redo_count += 1


class _CInstanceStub:
    def __init__(self, song: _SongStub) -> None:
        self._song = song

    def song(self) -> _SongStub:
        return self._song


class TestMidiBusAndModes(unittest.TestCase):
    def test_mode_a_and_mode_b_bijective_mapping_all_160_pads(self) -> None:
        transport = InMemoryMidiTransport()
        engine = SP404MidiEngine(transport, mode=MidiMode.MODE_A)
        for slot in range(TOTAL_PADS):
            bank_idx, pad_idx = divmod(slot, 16)
            ch_a, note_a = pad_to_mode_a(bank_idx, pad_idx)
            self.assertEqual(mode_a_to_pad(ch_a, note_a), (bank_idx, pad_idx))
            self.assertEqual(ch_a, 0 if bank_idx < 5 else 1)
            self.assertGreaterEqual(note_a, 36)
            self.assertLessEqual(note_a, 115)

            ch_b, note_b = pad_to_mode_b(bank_idx, pad_idx)
            self.assertEqual(mode_b_to_pad(ch_b, note_b), (bank_idx, pad_idx))
            self.assertEqual(engine.translate_pad_address(ch_a, note_a, src_mode=MidiMode.MODE_A, dst_mode=MidiMode.MODE_B), (ch_b, note_b))

        self.assertEqual(engine.route_incoming_note(CHROMATIC_WIRE_CHANNEL, 65, 110).kind, "chromatic")
        self.assertEqual(engine.route_incoming_note(VOCODER_WIRE_CHANNEL, 60, 100).kind, "vocoder")

    def test_fx_bus_state_and_efx_grab_cache_restore(self) -> None:
        transport = InMemoryMidiTransport()
        engine = SP404MidiEngine(transport)
        engine.set_bus_effect(0, 14)  # Slicer
        engine.set_bus_ctrl(0, 1, 25)
        engine.set_bus_ctrl(0, 2, 90)
        engine.set_bus_effect(4, 2)  # Input FX: Vocoder

        engine.engage_efx_grab(0, grab_effect_id=31, ctrl_overrides={1: 120, 2: 12})
        self.assertTrue(engine.buses[0].grab_active)
        self.assertEqual(engine.buses[0].effect_id, 31)
        self.assertEqual(engine.buses[0].ctrl1, 120)

        restored = engine.release_efx_grab(0)
        self.assertFalse(restored.grab_active)
        self.assertEqual(restored.effect_id, 14)
        self.assertEqual(restored.ctrl1, 25)
        self.assertEqual(restored.ctrl2, 90)
        self.assertIn(bytes((0xB0, FX_CC_GRAB, 127)), transport.sent)
        self.assertIn(bytes((0xB0, FX_CC_GRAB, 0)), transport.sent)
        self.assertIn(bytes((0xB0, FX_CC_SELECT, 14)), transport.sent)
        self.assertIn(bytes((0xB0, FX_CC_CTRL1, 25)), transport.sent)
        self.assertIn(bytes((0xB0, FX_CC_CTRL2, 90)), transport.sent)

    def test_remote_script_all_4_modes_and_fx_guard(self) -> None:
        filter_dev = _DeviceStub(
            name="Auto Filter",
            parameters=[_ParamStub("Device On"), _ParamStub("Freq"), _ParamStub("Reso"), _ParamStub("Drive")],
        )
        recall_dev = _DeviceStub(
            name="Open404_Bus_Recall.amxd",
            parameters=[_ParamStub("Device On")],
        )
        tracks = [_TrackStub(f"Track {i}", devices=[filter_dev, recall_dev]) for i in range(6)]
        song = _SongStub(tracks)
        surface = create_instance(_CInstanceStub(song))

        # Safe SysEx handshake
        in_p, out_p = surface.perform_safe_handshake(
            ["Built-in", "SP-404MKII MIDI"],
            ["Built-in", "SP-404MKII MIDI"],
            reply_bytes=build_identity_reply(fw_major=5, fw_minor=5, fw_patch=2),
        )
        self.assertEqual(in_p, "SP-404MKII MIDI")
        self.assertEqual(out_p, "SP-404MKII MIDI")
        self.assertIsNotNone(surface.handshake_result)
        self.assertTrue(surface.handshake_result.recognized)
        self.assertEqual(surface.handshake_result.firmware_version, "5.05.2")

        # Mode 1: Session Ring launch, stop, scene launch, and shift
        self.assertEqual(surface.selected_mode, MODE_SESSION)
        self.assertEqual(surface.handle_pad_press(1), "launch_clip:0:0")
        self.assertEqual(tracks[0].clip_slots[0].fired, 1)
        surface.set_sub_pad(True)
        self.assertEqual(surface.handle_pad_press(5), "stop_track:0")
        self.assertEqual(tracks[0].stopped, 1)
        self.assertEqual(surface.handle_pad_press(9), "launch_scene:0")
        self.assertEqual(song.scenes[0].fired, 1)
        self.assertEqual(surface.handle_pad_press(14), "ring_right")
        self.assertEqual(surface.session_ring.state.track_offset, 1)
        self.assertEqual(surface.handle_pad_press(16), "ring_down")
        self.assertEqual(surface.session_ring.state.scene_offset, 1)

        # Mode 2: Instrument passthrough disables forwarding suppression
        self.assertEqual(surface.handle_pad_press(2), f"mode:{MODE_INSTRUMENT}")
        self.assertIn(15, surface.feedback_channels)
        self.assertFalse(surface.elements.pads.buttons[0].suppress_forwarding)

        # Mode 3: CTRL 1-3 binds to Auto Filter, then engages FX Guard on Open404_Bus_Recall
        self.assertEqual(surface.handle_pad_press(3), f"mode:{MODE_DEVICE_MIXER}")
        surface.set_sub_pad(False)
        res = surface.handle_cc(0, 16, 127)
        self.assertTrue(res.startswith("device_param:1:"))
        self.assertAlmostEqual(filter_dev.parameters[1].value, 1.0, places=3)

        tracks[0].view.selected_device = recall_dev
        guarded = surface.handle_cc(0, 16, 64)
        self.assertEqual(guarded, "guarded_passthrough:ch1:cc16=64")
        self.assertTrue(surface.device_bus_mode.state.fx_guard_active)

        # Mode 4: DJ & Looper transport CCs
        surface.set_sub_pad(True)
        self.assertEqual(surface.handle_pad_press(4), f"mode:{MODE_DJ_LOOPER}")
        surface.set_sub_pad(False)
        self.assertTrue(surface.handle_cc(0, 8, 127).startswith("crossfader:"))
        self.assertEqual(surface.handle_cc(0, 88, 127), "record_toggle")
        self.assertTrue(song.record_mode)
        self.assertEqual(surface.handle_cc(0, 89, 127), "session_overdub_toggle")
        self.assertTrue(song.session_record)
        self.assertEqual(surface.handle_cc(0, 91, 127), "undo")
        self.assertEqual(surface.handle_cc(0, 91, 0), "redo")
        self.assertEqual((song.undo_count, song.redo_count), (1, 1))


if __name__ == "__main__":
    unittest.main()
