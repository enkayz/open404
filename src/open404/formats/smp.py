"""Lossless SP-404MKII .SMP <-> canonical 48 kHz 16-bit PCM WAV transcoder."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import struct

from open404.core.constants import (
    CANONICAL_BIT_DEPTH,
    CANONICAL_SAMPLE_RATE,
    DEFAULT_MONO_THRESHOLD_DB,
    WAV_FORMAT_IEEE_FLOAT,
    WAV_FORMAT_PCM,
)
from open404.core.dsp_resample import (
    collapse_to_mono,
    decode_audio_bytes,
    inspect_wav_format_tag,
    is_effectively_mono,
    sanitize_audio_for_sp404,
)
from open404.formats.padconf import create_timestamped_backup

SMP_MAGIC: bytes = b"RFWV"
SMP_HEADER_STRUCT_BYTES: int = 32
SMP_REMNANT_BYTES: int = 480
SMP_PCM_OFFSET: int = SMP_HEADER_STRUCT_BYTES + SMP_REMNANT_BYTES  # 512 bytes


class UnsupportedWavFormatError(ValueError):
    """Raised when reject_float=True encounters IEEE 32-bit float WAV input."""


@dataclass(slots=True)
class SMPContainer:
    """Decoded SP-404MKII .SMP container preserving the 480-byte buffer remnant."""

    sample_rate: int
    channels: int
    bit_depth: int
    pcm_bytes: bytes
    loop_start: int = 0
    loop_end: int = 0
    header_remnant: bytes = b"\x00" * SMP_REMNANT_BYTES

    @property
    def num_frames(self) -> int:
        frame_bytes = self.channels * (self.bit_depth // 8)
        return len(self.pcm_bytes) // frame_bytes if frame_bytes > 0 else 0


@dataclass(slots=True)
class TranscodeSummary:
    """Summary metadata returned by smp_to_wav / wav_to_smp operations."""

    output_path: Path
    sample_rate: int
    channels: int
    bit_depth: int
    num_frames: int
    collapsed_to_mono: bool
    source_format_tag: int
    backup_path: Path | None
    written: bool


def encode_smp(container: SMPContainer) -> bytes:
    """Encode an SMPContainer into the 512-byte RFWV header + LE 16-bit PCM format."""
    if container.sample_rate != CANONICAL_SAMPLE_RATE:
        raise ValueError(
            f".SMP requires {CANONICAL_SAMPLE_RATE} Hz, got {container.sample_rate} Hz"
        )
    if container.bit_depth != CANONICAL_BIT_DEPTH:
        raise ValueError(
            f".SMP requires {CANONICAL_BIT_DEPTH}-bit PCM, got {container.bit_depth}-bit"
        )
    if container.channels not in (1, 2):
        raise ValueError(f".SMP requires 1 or 2 channels, got {container.channels}")

    remnant = container.header_remnant
    if len(remnant) != SMP_REMNANT_BYTES:
        remnant = remnant[:SMP_REMNANT_BYTES].ljust(SMP_REMNANT_BYTES, b"\x00")

    pcm_len = len(container.pcm_bytes)
    total_size = SMP_PCM_OFFSET + pcm_len
    header = struct.pack(
        ">4sIIIIIII",
        SMP_MAGIC,
        total_size,
        container.sample_rate,
        container.channels,
        container.bit_depth,
        pcm_len,
        max(0, container.loop_start),
        max(0, container.loop_end),
    )
    return header + remnant + container.pcm_bytes


def decode_smp(data: bytes) -> SMPContainer:
    """Decode an SP-404MKII .SMP binary buffer."""
    if len(data) < SMP_PCM_OFFSET:
        raise ValueError(f".SMP buffer too short ({len(data)} < {SMP_PCM_OFFSET})")
    magic, total_size, sample_rate, channels, bit_depth, pcm_len, loop_start, loop_end = (
        struct.unpack_from(">4sIIIIIII", data, 0)
    )
    if magic != SMP_MAGIC:
        raise ValueError(f"Invalid .SMP magic: {magic!r} (expected {SMP_MAGIC!r})")
    if channels not in (1, 2):
        raise ValueError(f"Invalid .SMP channel count: {channels}")
    remnant = data[SMP_HEADER_STRUCT_BYTES:SMP_PCM_OFFSET]
    actual_end = min(len(data), SMP_PCM_OFFSET + pcm_len) if pcm_len > 0 else len(data)
    if total_size > SMP_PCM_OFFSET and total_size <= len(data) and pcm_len == 0:
        actual_end = total_size
    pcm_bytes = data[SMP_PCM_OFFSET:actual_end]
    return SMPContainer(
        sample_rate=sample_rate,
        channels=channels,
        bit_depth=bit_depth,
        pcm_bytes=pcm_bytes,
        loop_start=loop_start,
        loop_end=loop_end,
        header_remnant=remnant,
    )


def _build_smpl_chunk(sample_rate: int, loop_start: int, loop_end: int) -> bytes:
    """Build a RIFF 'smpl' chunk with one forward loop."""
    sample_period_ns = int(round(1_000_000_000.0 / float(sample_rate)))
    header = struct.pack(
        "<9I",
        0,  # manufacturer
        0,  # product
        sample_period_ns,
        60,  # MIDI unity note (C4)
        0,  # MIDI pitch fraction
        0,  # SMPTE format
        0,  # SMPTE offset
        1,  # num_sample_loops
        0,  # sampler_data
    )
    loop_entry = struct.pack(
        "<6I",
        0,  # cue point ID
        0,  # type (0 = forward loop)
        max(0, loop_start),
        max(0, loop_end),
        0,  # fraction
        0,  # play_count (0 = infinite)
    )
    body = header + loop_entry
    return b"smpl" + struct.pack("<I", len(body)) + body


def _build_cue_chunk(loop_start: int) -> bytes:
    """Build a RIFF 'cue ' chunk referencing the loop start frame."""
    body = struct.pack(
        "<I I I 4s I I I",
        1,  # num cue points
        1,  # ID
        max(0, loop_start),  # play order position
        b"data",
        0,  # chunk start
        0,  # block start
        max(0, loop_start),  # sample offset
    )
    return b"cue " + struct.pack("<I", len(body)) + body


def encode_canonical_wav(
    pcm_bytes: bytes,
    channels: int,
    sample_rate: int = CANONICAL_SAMPLE_RATE,
    *,
    loop_start: int | None = None,
    loop_end: int | None = None,
) -> bytes:
    """Encode 16-bit signed LE PCM bytes into a RIFF/WAVE file with optional loop chunks."""
    if channels not in (1, 2):
        raise ValueError(f"channels must be 1 or 2, got {channels}")
    block_align = channels * 2
    byte_rate = sample_rate * block_align
    fmt_body = struct.pack(
        "<HHIIHH",
        WAV_FORMAT_PCM,
        channels,
        sample_rate,
        byte_rate,
        block_align,
        CANONICAL_BIT_DEPTH,
    )
    chunks = [
        b"fmt " + struct.pack("<I", len(fmt_body)) + fmt_body,
        b"data" + struct.pack("<I", len(pcm_bytes)) + pcm_bytes,
    ]
    if len(pcm_bytes) & 1:
        chunks[-1] += b"\x00"
    if loop_start is not None and loop_end is not None and loop_end > loop_start:
        chunks.append(_build_smpl_chunk(sample_rate, loop_start, loop_end))
        chunks.append(_build_cue_chunk(loop_start))
    body = b"WAVE" + b"".join(chunks)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def smp_to_wav(
    smp_path: Path,
    wav_path: Path,
    *,
    dry_run: bool = True,
    confirm: bool = False,
) -> TranscodeSummary:
    """Convert an .SMP file into a canonical 48 kHz 16-bit RIFF/WAVE file."""
    container = decode_smp(smp_path.read_bytes())
    loop_start = container.loop_start if container.loop_end > container.loop_start else None
    loop_end = container.loop_end if container.loop_end > container.loop_start else None
    wav_bytes = encode_canonical_wav(
        container.pcm_bytes,
        channels=container.channels,
        sample_rate=container.sample_rate,
        loop_start=loop_start,
        loop_end=loop_end,
    )
    backup: Path | None = None
    written = False
    if not dry_run and confirm:
        wav_path.parent.mkdir(parents=True, exist_ok=True)
        backup = create_timestamped_backup(wav_path)
        wav_path.write_bytes(wav_bytes)
        written = True
    return TranscodeSummary(
        output_path=wav_path,
        sample_rate=container.sample_rate,
        channels=container.channels,
        bit_depth=container.bit_depth,
        num_frames=container.num_frames,
        collapsed_to_mono=False,
        source_format_tag=WAV_FORMAT_PCM,
        backup_path=backup,
        written=written,
    )


def wav_to_smp(
    wav_path: Path,
    smp_path: Path,
    *,
    reject_float: bool = False,
    auto_mono: bool = False,
    mono_threshold_db: float = DEFAULT_MONO_THRESHOLD_DB,
    normalize: bool = False,
    dry_run: bool = True,
    confirm: bool = False,
) -> TranscodeSummary:
    """Convert WAV/AIFF bytes into canonical 48 kHz 16-bit .SMP container."""
    raw = wav_path.read_bytes()
    if raw[:4] == b"RIFF" and raw[8:12] == b"WAVE":
        fmt_tag = inspect_wav_format_tag(raw)
        if reject_float and fmt_tag == WAV_FORMAT_IEEE_FLOAT:
            raise UnsupportedWavFormatError(
                f"{wav_path.name} uses IEEE 32-bit float (wFormatTag=3), "
                "which SP-404MKII refuses on SD import"
            )
    decoded = decode_audio_bytes(raw)
    result = sanitize_audio_for_sp404(
        decoded,
        auto_mono=auto_mono,
        mono_threshold_db=mono_threshold_db,
        normalize=normalize,
    )
    container = SMPContainer(
        sample_rate=result.sample_rate,
        channels=result.channels,
        bit_depth=result.bit_depth,
        pcm_bytes=result.pcm_bytes,
        loop_start=result.loop_start or 0,
        loop_end=result.loop_end or 0,
    )
    smp_bytes = encode_smp(container)
    backup: Path | None = None
    written = False
    if not dry_run and confirm:
        smp_path.parent.mkdir(parents=True, exist_ok=True)
        backup = create_timestamped_backup(smp_path)
        smp_path.write_bytes(smp_bytes)
        written = True
    return TranscodeSummary(
        output_path=smp_path,
        sample_rate=result.sample_rate,
        channels=result.channels,
        bit_depth=result.bit_depth,
        num_frames=result.num_frames,
        collapsed_to_mono=result.collapsed_to_mono,
        source_format_tag=result.source_format_tag,
        backup_path=backup,
        written=written,
    )


def check_dual_mono_collapse_pcm16(
    pcm_bytes: bytes,
    channels: int,
    *,
    threshold_db: float = DEFAULT_MONO_THRESHOLD_DB,
) -> tuple[bytes, int, bool]:
    """Collapse dual-mono 16-bit LE PCM to 1 channel to double voice polyphony."""
    if channels == 1:
        return pcm_bytes, 1, False
    if not is_effectively_mono(pcm_bytes, channels=channels, threshold_db=threshold_db):
        return pcm_bytes, channels, False
    count = len(pcm_bytes) // 2
    floats = [v / 32768.0 for v in struct.unpack(f"<{count}h", pcm_bytes[: count * 2])]
    mono = collapse_to_mono(floats, channels=channels)
    packed = struct.pack(
        f"<{len(mono)}h",
        *[max(-32768, min(32767, int(round(s * 32768.0)))) for s in mono],
    )
    return packed, 1, True
