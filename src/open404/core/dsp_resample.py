"""Pure-Python (+ optional numpy) 48 kHz windowed-sinc resampler & TPDF dither.

Handles RIFF/WAVE (PCM int 8/16/24/32, IEEE float 32/64, WAVE_FORMAT_EXTENSIBLE)
and AIFF/AIFF-C without relying on stdlib `wave` for reading so IEEE 32-bit
float files are explicitly detected and cleanly transcoded.
"""

from __future__ import annotations

import array
import math
from dataclasses import dataclass
from pathlib import Path
import random
import shutil
import struct
import subprocess
import tempfile
from typing import Sequence

from open404.core.constants import (
    CANONICAL_BIT_DEPTH,
    CANONICAL_SAMPLE_RATE,
    DEFAULT_MONO_THRESHOLD_DB,
    WAV_FORMAT_EXTENSIBLE,
    WAV_FORMAT_IEEE_FLOAT,
    WAV_FORMAT_PCM,
)

try:
    import numpy as _np  # type: ignore[import-not-found]
except ImportError:
    _np = None

# KS SubFormat GUIDs for WAVE_FORMAT_EXTENSIBLE
_SUBFORMAT_PCM = bytes.fromhex("0100000000001000800000aa00389b71")
_SUBFORMAT_IEEE_FLOAT = bytes.fromhex("0300000000001000800000aa00389b71")


class AudioDecodeError(ValueError):
    """Raised when an audio container cannot be parsed or is unsupported."""


@dataclass(slots=True)
class DecodedAudio:
    """Normalized floating-point interleaved audio decoded from WAV or AIFF."""

    samples: array.array
    sample_rate: int
    channels: int
    source_format_tag: int
    source_bit_depth: int
    loop_start: int | None = None
    loop_end: int | None = None

    @property
    def num_frames(self) -> int:
        return len(self.samples) // self.channels if self.channels > 0 else 0

    @property
    def is_float_source(self) -> bool:
        return self.source_format_tag == WAV_FORMAT_IEEE_FLOAT


@dataclass(slots=True)
class SanitizedAudioResult:
    """Output of the canonical 48 kHz 16-bit PCM sanitization pipeline."""

    pcm_bytes: bytes
    sample_rate: int
    channels: int
    bit_depth: int
    num_frames: int
    source_sample_rate: int
    source_channels: int
    source_format_tag: int
    collapsed_to_mono: bool
    loop_start: int | None
    loop_end: int | None


def _bessel_i0(x: float) -> float:
    """Modified Bessel function of the first kind, order 0 (Kaiser window)."""
    y = x * x * 0.25
    total = 1.0
    term = 1.0
    for k in range(1, 25):
        term *= y / (k * k)
        total += term
        if term < 1e-12 * total:
            break
    return total


def _decode_extended_80bit(raw: bytes) -> float:
    """Decode IEEE-754 80-bit big-endian extended float (AIFF sample rate)."""
    if len(raw) != 10:
        raise AudioDecodeError(f"Expected 10 bytes for 80-bit float, got {len(raw)}")
    exponent = ((raw[0] & 0x7F) << 8) | raw[1]
    mantissa = int.from_bytes(raw[2:10], "big")
    if exponent == 0 and mantissa == 0:
        return 0.0
    sign = -1.0 if (raw[0] & 0x80) else 1.0
    return sign * math.ldexp(float(mantissa), exponent - 16383 - 63)


def _decode_pcm_bytes(data: bytes, format_tag: int, bit_depth: int) -> array.array:
    """Convert raw little-endian WAV sample bytes into normalized float64 array."""
    out = array.array("d")
    if format_tag == WAV_FORMAT_PCM:
        if bit_depth == 8:
            out.extend((b - 128) / 128.0 for b in data)
            return out
        if bit_depth == 16:
            count = len(data) // 2
            raw_vals = struct.unpack(f"<{count}h", data[: count * 2])
            inv = 1.0 / 32768.0
            out.extend(v * inv for v in raw_vals)
            return out
        if bit_depth == 24:
            usable = (len(data) // 3) * 3
            inv = 1.0 / 8388608.0
            for idx in range(0, usable, 3):
                val = data[idx] | (data[idx + 1] << 8) | (data[idx + 2] << 16)
                if val & 0x800000:
                    val -= 0x1000000
                out.append(val * inv)
            return out
        if bit_depth == 32:
            count = len(data) // 4
            raw_vals = struct.unpack(f"<{count}i", data[: count * 4])
            inv = 1.0 / 2147483648.0
            out.extend(v * inv for v in raw_vals)
            return out
        raise AudioDecodeError(f"Unsupported integer PCM bit depth: {bit_depth}")
    if format_tag == WAV_FORMAT_IEEE_FLOAT:
        if bit_depth == 32:
            count = len(data) // 4
            out.extend(struct.unpack(f"<{count}f", data[: count * 4]))
            return out
        if bit_depth == 64:
            count = len(data) // 8
            out.extend(struct.unpack(f"<{count}d", data[: count * 8]))
            return out
        raise AudioDecodeError(f"Unsupported IEEE float bit depth: {bit_depth}")
    raise AudioDecodeError(f"Unsupported WAV format tag: {format_tag}")


def _decode_wav_bytes(data: bytes) -> DecodedAudio:
    if len(data) < 12 or data[0:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise AudioDecodeError("Not a valid RIFF/WAVE file")
    pos = 12
    end = len(data)
    fmt_tag: int | None = None
    channels = 0
    sample_rate = 0
    bit_depth = 0
    raw_audio = b""
    loop_start: int | None = None
    loop_end: int | None = None
    cue_first: int | None = None

    while pos + 8 <= end:
        chunk_id = data[pos : pos + 4]
        chunk_size = struct.unpack_from("<I", data, pos + 4)[0]
        payload_start = pos + 8
        payload_end = min(end, payload_start + chunk_size)
        payload = data[payload_start:payload_end]

        if chunk_id == b"fmt ":
            if len(payload) < 16:
                raise AudioDecodeError("Truncated WAV fmt chunk")
            fmt_tag, channels, sample_rate, _byte_rate, _block_align, bit_depth = (
                struct.unpack_from("<HHIIHH", payload, 0)
            )
            if fmt_tag == WAV_FORMAT_EXTENSIBLE:
                if len(payload) >= 40:
                    subformat = payload[24:40]
                    if subformat == _SUBFORMAT_PCM:
                        fmt_tag = WAV_FORMAT_PCM
                    elif subformat == _SUBFORMAT_IEEE_FLOAT:
                        fmt_tag = WAV_FORMAT_IEEE_FLOAT
                    else:
                        raise AudioDecodeError(
                            f"Unsupported WAVE_FORMAT_EXTENSIBLE SubFormat: {subformat.hex()}"
                        )
                else:
                    raise AudioDecodeError("Truncated WAVE_FORMAT_EXTENSIBLE fmt chunk")
        elif chunk_id == b"data":
            raw_audio = payload
        elif chunk_id == b"smpl" and len(payload) >= 60:
            num_loops = struct.unpack_from("<I", payload, 28)[0]
            if num_loops > 0:
                loop_start, loop_end = struct.unpack_from("<II", payload, 44)
        elif chunk_id == b"cue " and len(payload) >= 28:
            num_cues = struct.unpack_from("<I", payload, 0)[0]
            if num_cues > 0:
                cue_first = struct.unpack_from("<I", payload, 24)[0]

        pos = payload_start + chunk_size + (chunk_size & 1)

    if fmt_tag is None:
        raise AudioDecodeError("WAV file missing fmt chunk")
    if channels not in (1, 2):
        raise AudioDecodeError(f"Only mono/stereo WAV supported, got {channels} channels")
    if sample_rate <= 0:
        raise AudioDecodeError(f"Invalid WAV sample rate: {sample_rate}")

    samples = _decode_pcm_bytes(raw_audio, fmt_tag, bit_depth)
    if loop_start is None and cue_first is not None:
        loop_start = cue_first
    return DecodedAudio(
        samples=samples,
        sample_rate=sample_rate,
        channels=channels,
        source_format_tag=fmt_tag,
        source_bit_depth=bit_depth,
        loop_start=loop_start,
        loop_end=loop_end,
    )


def _decode_aiff_bytes(data: bytes) -> DecodedAudio:
    if len(data) < 12 or data[0:4] != b"FORM" or data[8:12] not in (b"AIFF", b"AIFC"):
        raise AudioDecodeError("Not a valid AIFF/AIFC file")
    is_aifc = data[8:12] == b"AIFC"
    pos = 12
    end = len(data)
    channels = 0
    bit_depth = 0
    sample_rate = 0
    raw_audio = b""
    comp_type = b"NONE"

    while pos + 8 <= end:
        chunk_id = data[pos : pos + 4]
        chunk_size = struct.unpack_from(">I", data, pos + 4)[0]
        payload_start = pos + 8
        payload_end = min(end, payload_start + chunk_size)
        payload = data[payload_start:payload_end]

        if chunk_id == b"COMM" and len(payload) >= 18:
            channels, _num_frames, bit_depth = struct.unpack_from(">HIH", payload, 0)
            sample_rate = int(round(_decode_extended_80bit(payload[8:18])))
            if is_aifc and len(payload) >= 22:
                comp_type = payload[18:22]
        elif chunk_id == b"SSND" and len(payload) >= 8:
            ssnd_offset = struct.unpack_from(">I", payload, 0)[0]
            raw_audio = payload[8 + ssnd_offset :]

        pos = payload_start + chunk_size + (chunk_size & 1)

    if channels not in (1, 2):
        raise AudioDecodeError(f"Only mono/stereo AIFF supported, got {channels} channels")
    if sample_rate <= 0:
        raise AudioDecodeError(f"Invalid AIFF sample rate: {sample_rate}")

    out = array.array("d")
    if comp_type in (b"NONE", b"twos"):
        source_tag = WAV_FORMAT_PCM
        if bit_depth == 8:
            out.extend(struct.unpack(f">{len(raw_audio)}b", raw_audio))
            out = array.array("d", (v / 128.0 for v in out))
        elif bit_depth == 16:
            count = len(raw_audio) // 2
            inv = 1.0 / 32768.0
            out.extend(v * inv for v in struct.unpack(f">{count}h", raw_audio[: count * 2]))
        elif bit_depth == 24:
            usable = (len(raw_audio) // 3) * 3
            inv = 1.0 / 8388608.0
            for idx in range(0, usable, 3):
                val = (raw_audio[idx] << 16) | (raw_audio[idx + 1] << 8) | raw_audio[idx + 2]
                if val & 0x800000:
                    val -= 0x1000000
                out.append(val * inv)
        elif bit_depth == 32:
            count = len(raw_audio) // 4
            inv = 1.0 / 2147483648.0
            out.extend(v * inv for v in struct.unpack(f">{count}i", raw_audio[: count * 4]))
        else:
            raise AudioDecodeError(f"Unsupported AIFF PCM bit depth: {bit_depth}")
    elif comp_type in (b"fl32", b"FL32"):
        source_tag = WAV_FORMAT_IEEE_FLOAT
        count = len(raw_audio) // 4
        out.extend(struct.unpack(f">{count}f", raw_audio[: count * 4]))
        bit_depth = 32
    elif comp_type == b"sowt":
        source_tag = WAV_FORMAT_PCM
        out = _decode_pcm_bytes(raw_audio, WAV_FORMAT_PCM, bit_depth)
    else:
        raise AudioDecodeError(f"Unsupported AIFC compression type: {comp_type!r}")

    return DecodedAudio(
        samples=out,
        sample_rate=sample_rate,
        channels=channels,
        source_format_tag=source_tag,
        source_bit_depth=bit_depth,
    )


def inspect_wav_format_tag(data: bytes) -> int:
    """Return effective WAV format tag (1=PCM, 3=IEEE float) without full decode."""
    if len(data) < 12 or data[0:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise AudioDecodeError("Not a valid RIFF/WAVE file")
    pos = 12
    end = len(data)
    while pos + 8 <= end:
        chunk_id = data[pos : pos + 4]
        chunk_size = struct.unpack_from("<I", data, pos + 4)[0]
        payload_start = pos + 8
        if chunk_id == b"fmt " and chunk_size >= 16:
            tag = struct.unpack_from("<H", data, payload_start)[0]
            if tag == WAV_FORMAT_EXTENSIBLE and chunk_size >= 40:
                subformat = data[payload_start + 24 : payload_start + 40]
                if subformat == _SUBFORMAT_PCM:
                    return WAV_FORMAT_PCM
                if subformat == _SUBFORMAT_IEEE_FLOAT:
                    return WAV_FORMAT_IEEE_FLOAT
            return tag
        pos = payload_start + chunk_size + (chunk_size & 1)
    raise AudioDecodeError("WAV file missing fmt chunk")


def decode_audio_bytes(data: bytes) -> DecodedAudio:
    """Decode WAV or AIFF bytes into normalized float64 interleaved samples."""
    if len(data) < 12:
        raise AudioDecodeError("Audio buffer too short")
    magic = data[0:4]
    if magic == b"RIFF" and data[8:12] == b"WAVE":
        return _decode_wav_bytes(data)
    if magic == b"FORM" and data[8:12] in (b"AIFF", b"AIFC"):
        return _decode_aiff_bytes(data)
    raise AudioDecodeError(f"Unsupported audio container magic: {magic!r}")


def decode_audio_file(path: Path) -> DecodedAudio:
    """Decode WAV/AIFF directly; optionally invoke ffmpeg for MP3/FLAC/OGG."""
    suffix = path.suffix.lower()
    if suffix in (".mp3", ".flac", ".ogg", ".m4a", ".aac"):
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            raise AudioDecodeError(
                f"Compressed format {suffix} requires ffmpeg on PATH, which was not found"
            )
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=True) as tmp:
            proc = subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-i",
                    str(path),
                    "-acodec",
                    "pcm_s16le",
                    "-ar",
                    str(CANONICAL_SAMPLE_RATE),
                    tmp.name,
                ],
                check=False,
                capture_output=True,
            )
            if proc.returncode != 0:
                stderr = proc.stderr.decode("utf-8", errors="replace").strip()
                raise AudioDecodeError(f"ffmpeg failed decoding {path}: {stderr}")
            return _decode_wav_bytes(Path(tmp.name).read_bytes())
    return decode_audio_bytes(path.read_bytes())


def is_effectively_mono(
    frames: Sequence[float] | Sequence[tuple[float, float]] | bytes,
    channels: int = 2,
    threshold_db: float = DEFAULT_MONO_THRESHOLD_DB,
) -> bool:
    """Return True if stereo L/R difference RMS is below threshold_db.

    Accepts:
    - 16-bit signed little-endian interleaved PCM ``bytes``
    - Sequence of ``(left, right)`` float pairs
    - Interleaved float sequence with ``channels`` (1 or 2)
    """
    if channels == 1:
        return True
    threshold_lin = 10.0 ** (threshold_db / 20.0)

    if isinstance(frames, (bytes, bytearray)):
        if len(frames) < 4:
            return True
        count = len(frames) // 2
        ints = struct.unpack(f"<{count}h", frames[: count * 2])
        inv = 1.0 / 32768.0
        n_pairs = len(ints) // 2
        if n_pairs == 0:
            return True
        sum_sq = 0.0
        for i in range(0, n_pairs * 2, 2):
            diff = (ints[i] - ints[i + 1]) * inv
            sum_sq += diff * diff
        rms_diff = math.sqrt(sum_sq / n_pairs)
        return rms_diff <= threshold_lin

    if not frames:
        return True
    first = frames[0]
    if isinstance(first, tuple):
        sum_sq = 0.0
        n_pairs = len(frames)
        for pair in frames:
            assert isinstance(pair, tuple)
            diff = float(pair[0]) - float(pair[1])
            sum_sq += diff * diff
        rms_diff = math.sqrt(sum_sq / n_pairs)
        return rms_diff <= threshold_lin

    n_pairs = len(frames) // 2
    if n_pairs == 0:
        return True
    sum_sq = 0.0
    for i in range(0, n_pairs * 2, 2):
        diff = float(frames[i]) - float(frames[i + 1])  # type: ignore[arg-type]
        sum_sq += diff * diff
    rms_diff = math.sqrt(sum_sq / n_pairs)
    return rms_diff <= threshold_lin


def collapse_to_mono(samples: Sequence[float] | array.array, channels: int = 2) -> array.array:
    """Fold interleaved multi-channel float samples to 1-channel mono average."""
    if channels == 1:
        return array.array("d", samples)
    out = array.array("d")
    inv_ch = 1.0 / float(channels)
    total = len(samples) - (len(samples) % channels)
    for i in range(0, total, channels):
        acc = 0.0
        for c in range(channels):
            acc += samples[i + c]
        out.append(acc * inv_ch)
    return out


def _build_polyphase_sinc_table(
    num_phases: int,
    taps: int,
    cutoff: float,
    kaiser_beta: float,
) -> list[list[float]]:
    """Precompute normalized Kaiser-windowed sinc filter bank."""
    half = taps / 2.0
    denom = _bessel_i0(kaiser_beta)
    table: list[list[float]] = []
    for p in range(num_phases):
        frac = p / float(num_phases)
        coeffs: list[float] = []
        weight_sum = 0.0
        for k in range(taps):
            rel = (k - (taps // 2 - 1)) - frac
            u = rel / half
            if abs(u) >= 1.0:
                window = 0.0
            else:
                window = _bessel_i0(kaiser_beta * math.sqrt(max(0.0, 1.0 - u * u))) / denom
            scaled = cutoff * rel
            if abs(scaled) < 1e-12:
                sinc_val = 1.0
            else:
                pix = math.pi * scaled
                sinc_val = math.sin(pix) / pix
            w = sinc_val * window * cutoff
            coeffs.append(w)
            weight_sum += w
        if abs(weight_sum) > 1e-12:
            inv_sum = 1.0 / weight_sum
            coeffs = [c * inv_sum for c in coeffs]
        table.append(coeffs)
    return table


def resample_polyphase_sinc(
    samples: Sequence[float] | array.array,
    channels: int,
    src_sr: int,
    dst_sr: int = CANONICAL_SAMPLE_RATE,
    num_zeros: int = 16,
    kaiser_beta: float = 8.6,
    num_phases: int = 512,
) -> array.array:
    """Resample interleaved samples using Kaiser-windowed polyphase sinc filter."""
    if src_sr <= 0 or dst_sr <= 0:
        raise ValueError("Sample rates must be positive")
    if channels not in (1, 2):
        raise ValueError(f"channels must be 1 or 2, got {channels}")
    src_frames = len(samples) // channels
    if src_frames == 0:
        return array.array("d")
    if src_sr == dst_sr:
        return array.array("d", samples[: src_frames * channels])

    ratio = dst_sr / float(src_sr)
    step = src_sr / float(dst_sr)
    dst_frames = max(1, int(round(src_frames * ratio)))
    cutoff = min(1.0, ratio)
    taps = max(8, num_zeros * 2)
    half_left = taps // 2 - 1

    # Optional numpy fast path
    if _np is not None:
        src_arr = _np.asarray(samples[: src_frames * channels], dtype=_np.float64).reshape(
            src_frames, channels
        )
        table = _np.asarray(
            _build_polyphase_sinc_table(num_phases, taps, cutoff, kaiser_beta),
            dtype=_np.float64,
        )
        out_arr = _np.zeros((dst_frames, channels), dtype=_np.float64)
        positions = _np.arange(dst_frames, dtype=_np.float64) * step
        base_idx = _np.floor(positions).astype(_np.int64)
        phase_idx = _np.minimum(
            num_phases - 1,
            _np.floor((positions - base_idx) * num_phases).astype(_np.int64),
        )
        tap_offsets = _np.arange(taps, dtype=_np.int64) - half_left
        indices = base_idx[:, None] + tap_offsets[None, :]
        valid = (indices >= 0) & (indices < src_frames)
        safe_indices = _np.clip(indices, 0, src_frames - 1)
        weights = table[phase_idx] * valid
        for ch in range(channels):
            gathered = src_arr[safe_indices, ch]
            out_arr[:, ch] = _np.sum(gathered * weights, axis=1)
        return array.array("d", out_arr.reshape(-1).tolist())

    # Pure-Python stdlib implementation
    table_py = _build_polyphase_sinc_table(num_phases, taps, cutoff, kaiser_beta)
    out = array.array("d", [0.0]) * (dst_frames * channels)
    for dst_i in range(dst_frames):
        pos = dst_i * step
        base = int(math.floor(pos))
        frac = pos - base
        phase = int(frac * num_phases)
        if phase >= num_phases:
            phase = num_phases - 1
        coeffs = table_py[phase]
        start_src = base - half_left
        if channels == 1:
            acc = 0.0
            for k in range(taps):
                si = start_src + k
                if 0 <= si < src_frames:
                    acc += samples[si] * coeffs[k]
            out[dst_i] = acc
        else:
            acc_l = 0.0
            acc_r = 0.0
            for k in range(taps):
                si = start_src + k
                if 0 <= si < src_frames:
                    w = coeffs[k]
                    off = si * 2
                    acc_l += samples[off] * w
                    acc_r += samples[off + 1] * w
            dst_off = dst_i * 2
            out[dst_off] = acc_l
            out[dst_off + 1] = acc_r
    return out


def quantize_tpdf_dither_16bit(
    samples: Sequence[float] | array.array,
    *,
    seed: int = 0x404,
) -> bytes:
    """Apply ±1 LSB TPDF dither and quantize normalized floats to 16-bit LE PCM."""
    rng = random.Random(seed)
    scale = 32767.0
    out = array.array("h")
    for s in samples:
        dither = rng.random() - rng.random()  # Triangular PDF in (-1.0, +1.0) LSB
        scaled = s * scale + dither
        if scaled > 32767.0:
            q = 32767
        elif scaled < -32768.0:
            q = -32768
        else:
            q = int(round(scaled))
        out.append(q)
    return struct.pack(f"<{len(out)}h", *out)


def rescale_frame_index(src_frame: int, src_sr: int, dst_sr: int = CANONICAL_SAMPLE_RATE) -> int:
    """Rescale a frame index from src_sr to dst_sr with integer rounding."""
    if src_sr <= 0 or dst_sr <= 0:
        raise ValueError("Sample rates must be positive")
    if src_frame <= 0:
        return 0
    return int(round(src_frame * float(dst_sr) / float(src_sr)))


def _apply_gain_or_normalize(
    samples: array.array,
    *,
    gain_db: float = 0.0,
    normalize: bool = False,
    target_peak_dbfs: float = -0.3,
) -> array.array:
    if not samples:
        return samples
    gain_lin = 10.0 ** (gain_db / 20.0)
    if normalize:
        peak = max(abs(v) for v in samples)
        if peak > 1e-12:
            target = 10.0 ** (target_peak_dbfs / 20.0)
            gain_lin *= target / peak
    if abs(gain_lin - 1.0) < 1e-9:
        return samples
    return array.array("d", (v * gain_lin for v in samples))


def sanitize_audio_for_sp404(
    decoded: DecodedAudio,
    *,
    auto_mono: bool = True,
    mono_threshold_db: float = DEFAULT_MONO_THRESHOLD_DB,
    gain_db: float = 0.0,
    normalize: bool = False,
    dither_seed: int = 0x404,
) -> SanitizedAudioResult:
    """Convert decoded audio into canonical 48 kHz 16-bit signed LE PCM."""
    samples = _apply_gain_or_normalize(
        array.array("d", decoded.samples),
        gain_db=gain_db,
        normalize=normalize,
    )
    channels = decoded.channels
    collapsed = False
    if auto_mono and channels == 2 and is_effectively_mono(samples, 2, mono_threshold_db):
        samples = collapse_to_mono(samples, 2)
        channels = 1
        collapsed = True

    resampled = resample_polyphase_sinc(
        samples,
        channels=channels,
        src_sr=decoded.sample_rate,
        dst_sr=CANONICAL_SAMPLE_RATE,
    )
    pcm_bytes = quantize_tpdf_dither_16bit(resampled, seed=dither_seed)
    num_frames = len(pcm_bytes) // (2 * channels)

    loop_start = (
        min(num_frames, rescale_frame_index(decoded.loop_start, decoded.sample_rate))
        if decoded.loop_start is not None
        else None
    )
    loop_end = (
        min(num_frames, rescale_frame_index(decoded.loop_end, decoded.sample_rate))
        if decoded.loop_end is not None
        else None
    )
    return SanitizedAudioResult(
        pcm_bytes=pcm_bytes,
        sample_rate=CANONICAL_SAMPLE_RATE,
        channels=channels,
        bit_depth=CANONICAL_BIT_DEPTH,
        num_frames=num_frames,
        source_sample_rate=decoded.sample_rate,
        source_channels=decoded.channels,
        source_format_tag=decoded.source_format_tag,
        collapsed_to_mono=collapsed,
        loop_start=loop_start,
        loop_end=loop_end,
    )
