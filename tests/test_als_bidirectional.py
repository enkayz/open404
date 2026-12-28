"""Bidirectional SP-404 PROJECT_nn <-> Ableton .als + M4L .amxd + SD validator tests."""

from __future__ import annotations

import math
from pathlib import Path
import struct
import tempfile
import unittest

from open404.core.constants import FX_CC_CTRL1, FX_CC_SELECT, PPQN
from open404.core.models import (
    BusRoute,
    LoopMode,
    MidiMode,
    PadEnvelope,
    PatternEvent,
    PatternSlot,
    SPProject,
)
from open404.daw.als_schema import read_als_xml
from open404.daw.als_to_sp import convert_als_to_sp_project
from open404.daw.m4l_builder import (
    AMXD_DEVICE_AUDIO,
    AMXD_DEVICE_MIDI,
    build_all_m4l_devices,
    unpack_amxd,
)
from open404.daw.sp_to_als import convert_sp_project_to_als
from open404.formats.pattern import (
    decode_pattern_bin,
    encode_pattern_bin,
    pattern_to_smf_bytes,
    smf_bytes_to_pattern,
)
from open404.formats.sdcard import build_sp_project_dir, load_sp_project, validate_sd_tree


def _sine_pcm16(frames: int, channels: int = 1, freq: float = 220.0) -> bytes:
    vals: list[int] = []
    for i in range(frames):
        s = int(round(12000.0 * math.sin(2.0 * math.pi * freq * i / 48_000.0)))
        for _ in range(channels):
            vals.append(s)
    return struct.pack(f"<{len(vals)}h", *vals)


class TestAlsBidirectional(unittest.TestCase):
    def test_pattern_bin_and_smf_bank_f_pad2_0x80_no_collision(self) -> None:
        # Slot 81 (Bank F Pad 2) maps to 0x2F + 81 == 0x80, verifying velocity disambiguation!
        pat = PatternSlot(
            slot_index=0,
            bars=2,
            bpm_hundredths=12400,
            events=[
                PatternEvent(tick=0, slot_index=0, velocity=110, duration_ticks=240, plocks={1: 99}),
                PatternEvent(tick=480, slot_index=81, velocity=95, duration_ticks=180),
                PatternEvent(tick=720, bus_channel=0, cc_number=FX_CC_SELECT, cc_value=14),
                PatternEvent(tick=960, bus_channel=1, cc_number=FX_CC_CTRL1, cc_value=77),
            ],
        )
        raw_bin = encode_pattern_bin(pat)
        reparsed = decode_pattern_bin(raw_bin, slot_index=0)
        note_evs = [e for e in reparsed.events if e.is_note_event]
        cc_evs = [e for e in reparsed.events if e.is_motion_cc]
        self.assertEqual(len(note_evs), 2)
        self.assertEqual(note_evs[0].slot_index, 0)
        self.assertEqual(note_evs[0].plocks, {1: 99})
        self.assertEqual(note_evs[1].slot_index, 81)
        self.assertEqual(len(cc_evs), 2)
        self.assertEqual((cc_evs[0].bus_channel, cc_evs[0].cc_number, cc_evs[0].cc_value), (0, FX_CC_SELECT, 14))

        smf = pattern_to_smf_bytes(pat, mode=MidiMode.MODE_B)
        from_smf = smf_bytes_to_pattern(smf, slot_index=0, mode=MidiMode.MODE_B)
        smf_notes = [e for e in from_smf.events if e.is_note_event]
        self.assertEqual(len(smf_notes), 2)
        self.assertEqual(smf_notes[1].slot_index, 81)
        self.assertEqual(smf_notes[0].plocks, {1: 99})

    def test_sp_project_to_als_and_back_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = SPProject.create_empty(project_number=1, name="DEMO404", bpm=123.5)

            p0 = proj.pads[0]
            p0.populated = True
            p0.name = "KICK"
            p0.channels = 1
            p0.raw_pcm = _sine_pcm16(2400, channels=1, freq=110.0)
            p0.start_frame = 20
            p0.end_frame = 2400
            p0.loop_frame = 400
            p0.loop_mode = LoopMode.FORWARD
            p0.gate = True
            p0.mute_group = 2
            p0.bus_route = BusRoute.BUS_1
            p0.pitch_semitones = -2
            p0.fine_cents = 15
            p0.envelope = PadEnvelope(attack=4, hold=90, release=12)

            p16 = proj.pads[16]  # Bank B Pad 1
            p16.populated = True
            p16.name = "HAT"
            p16.channels = 2
            p16.raw_pcm = _sine_pcm16(1200, channels=2, freq=880.0)
            p16.end_frame = 1200
            p16.mute_group = 2

            proj.patterns[0] = PatternSlot(
                slot_index=0,
                bars=2,
                bpm_hundredths=12350,
                events=[
                    PatternEvent(tick=0, slot_index=0, velocity=120, duration_ticks=PPQN // 2),
                    PatternEvent(tick=PPQN, slot_index=16, velocity=88, duration_ticks=PPQN // 4),
                    PatternEvent(tick=PPQN * 2, bus_channel=0, cc_number=FX_CC_CTRL1, cc_value=101),
                ],
            )

            sp_dir = root / "EXPORT" / "PROJECT" / "PROJECT_01"
            sd_rep = build_sp_project_dir(proj, sp_dir, dry_run=False, confirm=True)
            self.assertFalse(sd_rep.dry_run)
            self.assertTrue(validate_sd_tree(sp_dir).is_valid)

            # SP -> ALS (10-track Drum Rack)
            als_rep = convert_sp_project_to_als(sp_dir, root / "live_out", set_name="DemoSet", dry_run=False, confirm=True)
            self.assertTrue(als_rep.als_path.exists())
            self.assertEqual(als_rep.samples_exported, 2)
            self.assertEqual(als_rep.patterns_exported, 1)

            # Verify inverted ReceivingNote (128 - 36 == 92) inside generated .als XML
            xml_root = read_als_xml(als_rep.als_path).getroot()
            assert xml_root is not None
            first_branch = xml_root.find(".//DrumBranch")
            self.assertIsNotNone(first_branch)
            assert first_branch is not None
            recv_el = first_branch.find("ReceivingNote")
            self.assertIsNotNone(recv_el)
            self.assertEqual(recv_el.get("Value"), "92")

            # ALS -> SP
            back_rep = convert_als_to_sp_project(
                als_rep.als_path,
                root / "sp_back",
                project_number=2,
                auto_mono=True,
                boot_date_str="20261228",
                dry_run=False,
                confirm=True,
            )
            self.assertAlmostEqual(back_rep.tempo_bpm, 123.5, places=1)
            self.assertEqual(back_rep.samples_imported, 2)
            self.assertEqual(back_rep.mono_collapsed, 1)  # Dual-mono Bank B hat collapsed
            self.assertEqual(back_rep.patterns_compiled, 1)
            self.assertTrue((back_rep.project_dir / "PICTURE" / "startup_1.bmp").exists())
            self.assertTrue(validate_sd_tree(back_rep.project_dir).is_valid)

            reloaded = load_sp_project(back_rep.project_dir)
            self.assertTrue(reloaded.pads[0].populated)
            self.assertEqual(reloaded.pads[0].mute_group, 2)
            self.assertEqual(reloaded.pads[0].pitch_semitones, -2)
            self.assertEqual(reloaded.pads[0].loop_mode, LoopMode.FORWARD)
            self.assertEqual(reloaded.pads[16].channels, 1)
            self.assertIn(0, reloaded.patterns)

    def test_single_rack_mode_and_m4l_amxd_container_pack_unpack(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "m4l"
            planned = build_all_m4l_devices(out_dir, dry_run=False, confirm=True)
            self.assertEqual(len(planned), 6)
            for name, expected_type in [
                ("Open404_Bus_Recall.amxd", AMXD_DEVICE_MIDI),
                ("Open404_Pattern_Launcher.amxd", AMXD_DEVICE_MIDI),
                ("Open404_Audio_Insert.amxd", AMXD_DEVICE_AUDIO),
            ]:
                dev_type, meta_ver, patcher = unpack_amxd((out_dir / name).read_bytes())
                self.assertEqual(dev_type, expected_type)
                self.assertEqual(meta_ver, 7)
                self.assertIn("patcher", patcher)


if __name__ == "__main__":
    unittest.main()
