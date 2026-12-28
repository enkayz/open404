"""Tests for .SMP <-> 48kHz 16-bit WAV transcoding, float rejection, resampling, and BMP."""

from __future__ import annotations

import math
from pathlib import Path
import struct
import tempfile
import unittest

from open404.core.constants import CANONICAL_SAMPLE_RATE, WAV_FORMAT_IEEE_FLOAT, WAV_FORMAT_PCM
from open404.core.dsp_resample import (
    decode_audio_bytes,
    inspect_wav_format_tag,
    is_effectively_mono,
    rescale_frame_index,
)
from open404.formats.pict_bmp import (
    BMP_TOTAL_BYTES,
    atkinson_dither,
    decode_monochrome_bmp_128x64,
    encode_monochrome_bmp_128x64,
    render_project_boot_bmp,
)
from open404.formats.smp import (
    SMPContainer,
    UnsupportedWavFormatError,
    decode_smp,
    encode_canonical_wav,
    encode_smp,
    smp_to_wav,
    wav_to_smp,
)


def _make_ieee_float32_wav(sample_rate: int, frames: int, *, stereo_identical: bool) -> bytes:
    channels = 2
    samples: list[float] = []
    for i in range(frames):
        left = 0.5 * math.sin(2.0 * math.pi * 440.0 * i / sample_rate)
        right = left if stereo_identical else 0.5 * math.cos(2.0 * math.pi * 660.0 * i / sample_rate)
        samples.extend((left, right))
    data_bytes = struct.pack(f"<{len(samples)}f", *samples)
    block_align = channels * 4
    fmt_body = struct.pack(
        "<HHIIHH",
        WAV_FORMAT_IEEE_FLOAT,
        channels,
        sample_rate,
        sample_rate * block_align,
        block_align,
        32,
    )
    body = (
        b"WAVE"
        + b"fmt "
        + struct.pack("<I", len(fmt_body))
        + fmt_body
        + b"data"
        + struct.pack("<I", len(data_bytes))
        + data_bytes
    )
    return b"RIFF" + struct.pack("<I", len(body)) + body


class TestSmpWavTranscode(unittest.TestCase):
    def test_float32_44100_rejection_and_dual_mono_collapse_transcode(self) -> None:
        wav_bytes = _make_ieee_float32_wav(44_100, 4410, stereo_identical=True)
        self.assertEqual(inspect_wav_format_tag(wav_bytes), WAV_FORMAT_IEEE_FLOAT)

        decoded = decode_audio_bytes(wav_bytes)
        self.assertTrue(is_effectively_mono(decoded.samples, channels=2, threshold_db=-60.0))

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "dual_mono_float.wav"
            dst = Path(tmp) / "SMPL0001.SMP"
            src.write_bytes(wav_bytes)

            with self.assertRaises(UnsupportedWavFormatError):
                wav_to_smp(src, dst, reject_float=True, dry_run=False, confirm=True)

            summary = wav_to_smp(src, dst, auto_mono=True, dry_run=False, confirm=True)
            self.assertTrue(summary.written)
            self.assertTrue(summary.collapsed_to_mono)
            self.assertEqual(summary.sample_rate, CANONICAL_SAMPLE_RATE)
            self.assertEqual(summary.channels, 1)
            self.assertEqual(summary.bit_depth, 16)
            self.assertAlmostEqual(summary.num_frames, 4800, delta=2)

            # Frame index rescaling accuracy (44.1 kHz -> 48 kHz)
            self.assertEqual(rescale_frame_index(4410, 44_100), 4800)

            # Decode back to canonical WAV with loop points preserved
            smp = decode_smp(dst.read_bytes())
            self.assertEqual(smp.sample_rate, 48_000)
            self.assertEqual(smp.channels, 1)
            wav_out = Path(tmp) / "out.wav"
            smp_to_wav(dst, wav_out, dry_run=False, confirm=True)
            out_bytes = wav_out.read_bytes()
            self.assertEqual(inspect_wav_format_tag(out_bytes), WAV_FORMAT_PCM)

    def test_true_stereo_is_not_collapsed(self) -> None:
        wav_bytes = _make_ieee_float32_wav(48_000, 1024, stereo_identical=False)
        decoded = decode_audio_bytes(wav_bytes)
        self.assertFalse(is_effectively_mono(decoded.samples, channels=2, threshold_db=-60.0))

    def test_smp_header_remnant_and_wav_loop_chunks_roundtrip(self) -> None:
        pcm = struct.pack("<8h", 0, 1000, -1000, 2000, -2000, 500, -500, 0)
        remnant = bytes((i * 3) & 0xFF for i in range(480))
        container = SMPContainer(
            sample_rate=48_000,
            channels=2,
            bit_depth=16,
            pcm_bytes=pcm,
            loop_start=1,
            loop_end=3,
            header_remnant=remnant,
        )
        raw_smp = encode_smp(container)
        decoded_smp = decode_smp(raw_smp)
        self.assertEqual(decoded_smp.header_remnant, remnant)
        self.assertEqual(decoded_smp.pcm_bytes, pcm)
        self.assertEqual((decoded_smp.loop_start, decoded_smp.loop_end), (1, 3))

        wav = encode_canonical_wav(pcm, channels=2, sample_rate=48_000, loop_start=1, loop_end=3)
        self.assertIn(b"smpl", wav)
        self.assertIn(b"cue ", wav)
        reparsed = decode_audio_bytes(wav)
        self.assertEqual((reparsed.loop_start, reparsed.loop_end), (1, 3))

    def test_128x64_atkinson_dither_boot_bmp_roundtrip(self) -> None:
        grad = [[(x * 2) % 256 for x in range(128)] for _ in range(64)]
        dithered = atkinson_dither(grad)
        encoded = encode_monochrome_bmp_128x64(dithered)
        self.assertEqual(len(encoded), BMP_TOTAL_BYTES)
        self.assertEqual(decode_monochrome_bmp_128x64(encoded), dithered)

        boot_bmp = render_project_boot_bmp("LIVE SET", 124.5, "20261228", ["A", "C", "J"])
        self.assertEqual(len(boot_bmp), BMP_TOTAL_BYTES)
        self.assertEqual(boot_bmp[0:2], b"BM")


if __name__ == "__main__":
    unittest.main()
