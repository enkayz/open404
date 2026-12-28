"""Round-trip preservation, diff reporting, and backup guard tests for PADCONF.BIN."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from open404.core.constants import (
    PADCONF_HEADER_BYTES,
    PADCONF_LEGACY_SIZE_BYTES,
    PADCONF_RECORD_BYTES,
    PADCONF_SIZE_BYTES,
    TOTAL_PADS,
)
from open404.core.models import BusRoute, LoopMode, PadEnvelope
from open404.formats.padconf import PadConfOverlay, save_padconf


class TestPadConfRoundTrip(unittest.TestCase):
    def test_exact_52000_byte_overlay_preserves_unknown_bytes(self) -> None:
        raw = bytearray(b"\xA5" * PADCONF_SIZE_BYTES)
        # Seed distinct sentinel values inside unmapped header and pad-record tail slices
        for slot in range(TOTAL_PADS):
            base = PADCONF_HEADER_BYTES + slot * PADCONF_RECORD_BYTES
            raw[base + 0x14] = 0xC0  # Preserve upper 2 unknown flag bits (DOOM OS/v5+)
            raw[base + 0x2A] = (slot * 7) & 0xFF
            raw[base + PADCONF_RECORD_BYTES - 1] = (0xFE - slot) & 0xFF

        overlay = PadConfOverlay(raw)
        self.assertEqual(len(overlay), PADCONF_SIZE_BYTES)

        pad = overlay.read_pad(5)
        pad.populated = True
        pad.name = "KICK808"
        pad.bpm = 128.5
        pad.start_frame = 120
        pad.end_frame = 48_000
        pad.loop_frame = 4_800
        pad.gate = True
        pad.loop_mode = LoopMode.PING_PONG
        pad.reverse = True
        pad.bpm_sync = True
        pad.vinyl_mode = False
        pad.mute_group = 3
        pad.bus_route = BusRoute.BUS_2
        pad.envelope = PadEnvelope(attack=5, hold=100, release=24)
        overlay.patch_pad(pad)

        # Verify upper 2 bits of flags survived untouched
        pad5_base = PADCONF_HEADER_BYTES + 5 * PADCONF_RECORD_BYTES
        self.assertEqual(overlay.read_u8(pad5_base + 0x14) & 0xC0, 0xC0)

        # Verify every byte outside mutated pad 5 slice is byte-for-byte identical
        after = overlay.to_bytes()
        self.assertEqual(raw[:pad5_base], after[:pad5_base])
        self.assertEqual(raw[pad5_base + 0x2A :], after[pad5_base + 0x2A :])

        # Verify round-trip decode matches written fields
        reparsed = PadConfOverlay(after).read_pad(5)
        self.assertTrue(reparsed.populated)
        self.assertEqual(reparsed.name, "KICK808")
        self.assertAlmostEqual(reparsed.bpm, 128.5, places=2)
        self.assertEqual(reparsed.start_frame, 120)
        self.assertEqual(reparsed.end_frame, 48_000)
        self.assertEqual(reparsed.loop_frame, 4_800)
        self.assertTrue(reparsed.gate)
        self.assertEqual(reparsed.loop_mode, LoopMode.PING_PONG)
        self.assertTrue(reparsed.reverse)
        self.assertEqual(reparsed.mute_group, 3)
        self.assertEqual(reparsed.bus_route, BusRoute.BUS_2)
        self.assertEqual(reparsed.envelope.release, 24)

        # Verify diff report names modified field
        report = PadConfOverlay(raw).format_diff(overlay)
        self.assertIn("pad[A06]", report)

    def test_legacy_31488_upgrade_and_destructive_write_guard(self) -> None:
        legacy = bytes(range(256)) * (PADCONF_LEGACY_SIZE_BYTES // 256)
        self.assertEqual(len(legacy), PADCONF_LEGACY_SIZE_BYTES)
        overlay = PadConfOverlay(legacy)
        self.assertTrue(overlay.upgraded_from_legacy)
        self.assertEqual(len(overlay), PADCONF_SIZE_BYTES)

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "PADCONF.BIN"
            # Default dry_run=True writes nothing
            self.assertIsNone(save_padconf(target, overlay))
            self.assertFalse(target.exists())

            # dry_run=False without confirm=True still writes nothing
            self.assertIsNone(save_padconf(target, overlay, dry_run=False, confirm=False))
            self.assertFalse(target.exists())

            # First confirmed write creates file with no backup
            self.assertIsNone(save_padconf(target, overlay, dry_run=False, confirm=True))
            self.assertEqual(target.read_bytes(), overlay.to_bytes())

            # Second confirmed write creates timestamped .bak copy
            overlay.project_bpm_hundredths = 13500
            backup = save_padconf(target, overlay, dry_run=False, confirm=True)
            self.assertIsNotNone(backup)
            assert backup is not None
            self.assertTrue(backup.exists())
            self.assertTrue(backup.name.endswith(".bak"))
            self.assertEqual(len(PadConfOverlay.from_file(target)), PADCONF_SIZE_BYTES)


if __name__ == "__main__":
    unittest.main()
