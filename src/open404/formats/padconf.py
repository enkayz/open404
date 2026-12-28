"""Byte-preserving 52,000-byte PADCONF.BIN OverlayBuffer and diff inspector."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import shutil
import struct
from typing import Callable

from open404.core.constants import (
    BPM_HUNDREDTHS_DEFAULT,
    NUM_BANKS,
    PADCONF_HEADER_BYTES,
    PADCONF_LEGACY_HEADER_BYTES,
    PADCONF_LEGACY_RECORD_BYTES,
    PADCONF_LEGACY_SIZE_BYTES,
    PADCONF_RECORD_BYTES,
    PADCONF_SIZE_BYTES,
    TOTAL_PADS,
    pad_label,
)
from open404.core.models import (
    BusRoute,
    LoopMode,
    PadEnvelope,
    PadSlot,
    SPProject,
)

# Header byte offsets (little-endian)
_HDR_MAGIC_OFFSET = 0x0000
_HDR_MAGIC_BYTES = b"PC4K"
_HDR_BPM_OFFSET = 0x0004  # uint16 LE (hundredths)
_HDR_NAME_OFFSET = 0x0006  # 16-byte ASCII
_HDR_NAME_LEN = 16
_HDR_BANK_BPMS_OFFSET = 0x0016  # 10 * uint16 LE (20 bytes -> 0x0029)

# Per-pad record offsets (within 324-byte record starting at 160 + slot * 324)
_REC_POPULATED = 0x00  # uint8
_REC_CHANNELS = 0x01  # uint8
_REC_BPM = 0x02  # uint16 LE
_REC_START_FRAME = 0x04  # uint32 LE
_REC_END_FRAME = 0x08  # uint32 LE
_REC_LOOP_FRAME = 0x0C  # uint32 LE
_REC_VOLUME = 0x10  # uint8
_REC_PAN = 0x11  # uint8
_REC_PITCH = 0x12  # int8
_REC_FINE = 0x13  # int8
_REC_FLAGS = 0x14  # uint8 bitmask (bits 6-7 preserved untouched)
_REC_MUTE_GROUP = 0x15  # uint8
_REC_BUS_ROUTE = 0x16  # uint8
_REC_ATTACK = 0x17  # uint8
_REC_HOLD = 0x18  # uint8
_REC_RELEASE = 0x19  # uint8
_REC_NAME = 0x1A  # 16-byte ASCII (0x1A..0x29)
_REC_NAME_LEN = 16

# Flag bit positions within _REC_FLAGS (bits 6..7 preserved for firmware/DOOM OS)
_FLAG_GATE = 1 << 0
_FLAG_LOOP = 1 << 1
_FLAG_PING_PONG = 1 << 2
_FLAG_REVERSE = 1 << 3
_FLAG_BPM_SYNC = 1 << 4
_FLAG_VINYL_MODE = 1 << 5
_FLAG_KNOWN_MASK = (
    _FLAG_GATE
    | _FLAG_LOOP
    | _FLAG_PING_PONG
    | _FLAG_REVERSE
    | _FLAG_BPM_SYNC
    | _FLAG_VINYL_MODE
)


@dataclass(frozen=True, slots=True)
class ByteDiff:
    """Single contiguous byte difference between two OverlayBuffer instances."""

    offset: int
    before: bytes
    after: bytes

    @property
    def end(self) -> int:
        return self.offset + len(self.after)


def create_timestamped_backup(path: Path) -> Path | None:
    """Create a timestamped .bak copy of an existing file before overwriting."""
    if not path.exists() or not path.is_file():
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_path = path.with_name(f"{path.name}.{stamp}.bak")
    counter = 1
    while backup_path.exists():
        backup_path = path.with_name(f"{path.name}.{stamp}_{counter}.bak")
        counter += 1
    shutil.copy2(path, backup_path)
    return backup_path


def _encode_ascii_fixed(text: str, length: int) -> bytes:
    cleaned = text.encode("ascii", errors="replace")[:length]
    return cleaned.ljust(length, b"\x00")


def _decode_ascii_fixed(raw: bytes) -> str:
    return raw.split(b"\x00", 1)[0].decode("ascii", errors="replace").strip()


class OverlayBuffer:
    """Byte-preserving mutable overlay over an existing binary blob.

    Never zero-fills or reconstructs unaddressed slices; tracks every mutated
    offset range so diff reporting and round-trip audits remain exact.
    """

    def __init__(self, raw: bytes | bytearray) -> None:
        self._original = bytes(raw)
        self._buf = bytearray(raw)
        self._dirty_ranges: list[tuple[int, int]] = []

    def __len__(self) -> int:
        return len(self._buf)

    @property
    def dirty_ranges(self) -> list[tuple[int, int]]:
        return list(self._dirty_ranges)

    def to_bytes(self) -> bytes:
        return bytes(self._buf)

    def read_bytes(self, offset: int, length: int) -> bytes:
        if offset < 0 or offset + length > len(self._buf):
            raise IndexError(f"Slice [{offset}:{offset + length}] out of bounds ({len(self._buf)})")
        return bytes(self._buf[offset : offset + length])

    def write_bytes(self, offset: int, data: bytes) -> None:
        end = offset + len(data)
        if offset < 0 or end > len(self._buf):
            raise IndexError(f"Write [{offset}:{end}] out of bounds ({len(self._buf)})")
        if self._buf[offset:end] != data:
            self._buf[offset:end] = data
            self._dirty_ranges.append((offset, end))

    def read_u8(self, offset: int) -> int:
        return self._buf[offset]

    def write_u8(self, offset: int, value: int) -> None:
        self.write_bytes(offset, struct.pack("<B", value & 0xFF))

    def read_i8(self, offset: int) -> int:
        return struct.unpack_from("<b", self._buf, offset)[0]

    def write_i8(self, offset: int, value: int) -> None:
        self.write_bytes(offset, struct.pack("<b", value))

    def read_u16_le(self, offset: int) -> int:
        return struct.unpack_from("<H", self._buf, offset)[0]

    def write_u16_le(self, offset: int, value: int) -> None:
        self.write_bytes(offset, struct.pack("<H", value))

    def read_u32_le(self, offset: int) -> int:
        return struct.unpack_from("<I", self._buf, offset)[0]

    def write_u32_le(self, offset: int, value: int) -> None:
        self.write_bytes(offset, struct.pack("<I", value))

    def diff(self, other: OverlayBuffer | bytes | bytearray) -> list[ByteDiff]:
        """Compute contiguous byte diffs between self (before) and other (after)."""
        target = other.to_bytes() if isinstance(other, OverlayBuffer) else bytes(other)
        if len(self._buf) != len(target):
            raise ValueError(f"Buffer length mismatch: {len(self._buf)} vs {len(target)}")
        diffs: list[ByteDiff] = []
        idx = 0
        total = len(self._buf)
        while idx < total:
            if self._buf[idx] != target[idx]:
                start = idx
                while idx < total and self._buf[idx] != target[idx]:
                    idx += 1
                diffs.append(
                    ByteDiff(
                        offset=start,
                        before=bytes(self._buf[start:idx]),
                        after=target[start:idx],
                    )
                )
            else:
                idx += 1
        return diffs

    def diff_from_original(self) -> list[ByteDiff]:
        """Return contiguous byte diffs introduced relative to the initial buffer."""
        return OverlayBuffer(self._original).diff(self._buf)

    def format_diff_report(
        self,
        other: OverlayBuffer | bytes | bytearray,
        field_resolver: Callable[[int], str] | None = None,
    ) -> str:
        """Render a human-readable hex diff report with optional field annotations."""
        diffs = self.diff(other)
        if not diffs:
            return "No byte differences detected."
        lines: list[str] = [f"Detected {len(diffs)} modified range(s):"]
        for d in diffs:
            label = f" [{field_resolver(d.offset)}]" if field_resolver is not None else ""
            lines.append(
                f"  0x{d.offset:04X}..0x{d.end - 1:04X} ({len(d.before)}B){label}: "
                f"{d.before.hex()} -> {d.after.hex()}"
            )
        return "\n".join(lines)


def describe_padconf_offset(offset: int) -> str:
    """Resolve a byte offset inside a 52,000-byte PADCONF.BIN into a field label."""
    if offset < PADCONF_HEADER_BYTES:
        if offset < 4:
            return "header.magic"
        if _HDR_BPM_OFFSET <= offset < _HDR_BPM_OFFSET + 2:
            return "header.bpm_hundredths"
        if _HDR_NAME_OFFSET <= offset < _HDR_NAME_OFFSET + _HDR_NAME_LEN:
            return "header.project_name"
        if _HDR_BANK_BPMS_OFFSET <= offset < _HDR_BANK_BPMS_OFFSET + NUM_BANKS * 2:
            bank_idx = (offset - _HDR_BANK_BPMS_OFFSET) // 2
            return f"header.bank_{bank_idx}_bpm"
        return "header.extended_reserved"
    rel = offset - PADCONF_HEADER_BYTES
    slot_idx, rec_off = divmod(rel, PADCONF_RECORD_BYTES)
    if slot_idx >= TOTAL_PADS:
        return "trailing.reserved"
    label = pad_label(slot_idx)
    field_map = {
        _REC_POPULATED: "populated",
        _REC_CHANNELS: "channels",
        _REC_BPM: "bpm_hundredths",
        _REC_BPM + 1: "bpm_hundredths",
        _REC_VOLUME: "volume",
        _REC_PAN: "pan",
        _REC_PITCH: "pitch_semitones",
        _REC_FINE: "fine_cents",
        _REC_FLAGS: "flags",
        _REC_MUTE_GROUP: "mute_group",
        _REC_BUS_ROUTE: "bus_route",
        _REC_ATTACK: "attack",
        _REC_HOLD: "hold",
        _REC_RELEASE: "release",
    }
    if rec_off in field_map:
        return f"pad[{label}].{field_map[rec_off]}"
    if _REC_START_FRAME <= rec_off < _REC_START_FRAME + 4:
        return f"pad[{label}].start_frame"
    if _REC_END_FRAME <= rec_off < _REC_END_FRAME + 4:
        return f"pad[{label}].end_frame"
    if _REC_LOOP_FRAME <= rec_off < _REC_LOOP_FRAME + 4:
        return f"pad[{label}].loop_frame"
    if _REC_NAME <= rec_off < _REC_NAME + _REC_NAME_LEN:
        return f"pad[{label}].name"
    return f"pad[{label}].extended_reserved+0x{rec_off:03X}"


def _upgrade_legacy_31488(raw: bytes) -> bytes:
    """Lift a legacy 31,488-byte PADCONF.BIN into the canonical 52,000-byte layout."""
    out = bytearray(PADCONF_SIZE_BYTES)
    header_copy_len = min(PADCONF_LEGACY_HEADER_BYTES, PADCONF_HEADER_BYTES)
    out[:header_copy_len] = raw[:header_copy_len]
    for slot in range(TOTAL_PADS):
        src_base = PADCONF_LEGACY_HEADER_BYTES + slot * PADCONF_LEGACY_RECORD_BYTES
        dst_base = PADCONF_HEADER_BYTES + slot * PADCONF_RECORD_BYTES
        out[dst_base : dst_base + PADCONF_LEGACY_RECORD_BYTES] = raw[
            src_base : src_base + PADCONF_LEGACY_RECORD_BYTES
        ]
    return bytes(out)


class PadConfOverlay(OverlayBuffer):
    """Structured read/patch overlay for 52,000-byte (0xCB20) PADCONF.BIN files."""

    def __init__(self, raw: bytes | bytearray, *, upgraded_from_legacy: bool = False) -> None:
        if len(raw) == PADCONF_LEGACY_SIZE_BYTES:
            raw = _upgrade_legacy_31488(bytes(raw))
            upgraded_from_legacy = True
        if len(raw) != PADCONF_SIZE_BYTES:
            raise ValueError(
                f"PADCONF.BIN must be {PADCONF_SIZE_BYTES} bytes (or legacy "
                f"{PADCONF_LEGACY_SIZE_BYTES}), got {len(raw)}"
            )
        super().__init__(raw)
        self.upgraded_from_legacy = upgraded_from_legacy

    @classmethod
    def create_default(cls, *, name: str = "OPEN404", bpm: float = 120.0) -> PadConfOverlay:
        buf = bytearray(PADCONF_SIZE_BYTES)
        buf[0:4] = _HDR_MAGIC_BYTES
        bpm_h = int(round(bpm * 100.0))
        struct.pack_into("<H", buf, _HDR_BPM_OFFSET, bpm_h)
        buf[_HDR_NAME_OFFSET : _HDR_NAME_OFFSET + _HDR_NAME_LEN] = _encode_ascii_fixed(
            name, _HDR_NAME_LEN
        )
        for bank_idx in range(NUM_BANKS):
            struct.pack_into("<H", buf, _HDR_BANK_BPMS_OFFSET + bank_idx * 2, bpm_h)
        for slot in range(TOTAL_PADS):
            base = PADCONF_HEADER_BYTES + slot * PADCONF_RECORD_BYTES
            buf[base + _REC_CHANNELS] = 2
            struct.pack_into("<H", buf, base + _REC_BPM, bpm_h)
            buf[base + _REC_VOLUME] = 100
            buf[base + _REC_PAN] = 64
            buf[base + _REC_FLAGS] = _FLAG_VINYL_MODE
            buf[base + _REC_HOLD] = 127
        return cls(buf)

    @classmethod
    def from_file(cls, path: Path) -> PadConfOverlay:
        return cls(path.read_bytes())

    def _pad_base(self, slot_idx: int) -> int:
        if not (0 <= slot_idx < TOTAL_PADS):
            raise ValueError(f"slot_idx must be in 0..{TOTAL_PADS - 1}, got {slot_idx}")
        return PADCONF_HEADER_BYTES + slot_idx * PADCONF_RECORD_BYTES

    @property
    def project_bpm_hundredths(self) -> int:
        val = self.read_u16_le(_HDR_BPM_OFFSET)
        return val if val > 0 else BPM_HUNDREDTHS_DEFAULT

    @project_bpm_hundredths.setter
    def project_bpm_hundredths(self, value: int) -> None:
        self.write_u16_le(_HDR_BPM_OFFSET, value)

    @property
    def project_name(self) -> str:
        return _decode_ascii_fixed(self.read_bytes(_HDR_NAME_OFFSET, _HDR_NAME_LEN))

    @project_name.setter
    def project_name(self, value: str) -> None:
        self.write_bytes(_HDR_NAME_OFFSET, _encode_ascii_fixed(value, _HDR_NAME_LEN))

    def read_bank_bpms(self) -> list[int]:
        out: list[int] = []
        for bank_idx in range(NUM_BANKS):
            val = self.read_u16_le(_HDR_BANK_BPMS_OFFSET + bank_idx * 2)
            out.append(val if val > 0 else self.project_bpm_hundredths)
        return out

    def write_bank_bpms(self, bank_bpms: list[int]) -> None:
        if len(bank_bpms) != NUM_BANKS:
            raise ValueError(f"Expected {NUM_BANKS} bank BPM values, got {len(bank_bpms)}")
        for bank_idx, bpm_h in enumerate(bank_bpms):
            self.write_u16_le(_HDR_BANK_BPMS_OFFSET + bank_idx * 2, bpm_h)

    def read_pad(self, slot_idx: int) -> PadSlot:
        base = self._pad_base(slot_idx)
        populated = bool(self.read_u8(base + _REC_POPULATED))
        raw_ch = self.read_u8(base + _REC_CHANNELS)
        channels = raw_ch if raw_ch in (1, 2) else 2
        bpm_h = self.read_u16_le(base + _REC_BPM)
        if bpm_h == 0:
            bpm_h = self.project_bpm_hundredths
        start_frame = self.read_u32_le(base + _REC_START_FRAME)
        end_frame = self.read_u32_le(base + _REC_END_FRAME)
        loop_frame = self.read_u32_le(base + _REC_LOOP_FRAME)
        volume = min(127, self.read_u8(base + _REC_VOLUME))
        pan = min(127, self.read_u8(base + _REC_PAN))
        pitch_semi = self.read_i8(base + _REC_PITCH)
        fine_cents = self.read_i8(base + _REC_FINE)
        flags = self.read_u8(base + _REC_FLAGS)
        gate = bool(flags & _FLAG_GATE)
        if flags & _FLAG_PING_PONG:
            loop_mode = LoopMode.PING_PONG
        elif flags & _FLAG_LOOP:
            loop_mode = LoopMode.FORWARD
        else:
            loop_mode = LoopMode.OFF
        reverse = bool(flags & _FLAG_REVERSE)
        bpm_sync = bool(flags & _FLAG_BPM_SYNC)
        vinyl_mode = bool(flags & _FLAG_VINYL_MODE)
        mute_group = min(10, self.read_u8(base + _REC_MUTE_GROUP))
        raw_bus = self.read_u8(base + _REC_BUS_ROUTE)
        bus_route = BusRoute(raw_bus) if raw_bus in (0, 1, 2) else BusRoute.DRY
        attack = min(127, self.read_u8(base + _REC_ATTACK))
        hold = min(127, self.read_u8(base + _REC_HOLD))
        release = min(127, self.read_u8(base + _REC_RELEASE))
        name = _decode_ascii_fixed(self.read_bytes(base + _REC_NAME, _REC_NAME_LEN))
        return PadSlot(
            slot_index=slot_idx,
            name=name,
            populated=populated,
            channels=channels,
            bpm_hundredths=bpm_h,
            start_frame=start_frame,
            end_frame=end_frame,
            loop_frame=loop_frame,
            volume=volume,
            pan=pan,
            pitch_semitones=pitch_semi,
            fine_cents=fine_cents,
            gate=gate,
            loop_mode=loop_mode,
            reverse=reverse,
            bpm_sync=bpm_sync,
            vinyl_mode=vinyl_mode,
            mute_group=mute_group,
            bus_route=bus_route,
            envelope=PadEnvelope(attack=attack, hold=hold, release=release),
        )

    def patch_pad(self, pad: PadSlot) -> None:
        """Mutate only verified pad bytes while leaving extended flags intact."""
        base = self._pad_base(pad.slot_index)
        self.write_u8(base + _REC_POPULATED, 1 if pad.populated else 0)
        self.write_u8(base + _REC_CHANNELS, pad.channels)
        self.write_u16_le(base + _REC_BPM, pad.bpm_hundredths)
        self.write_u32_le(base + _REC_START_FRAME, pad.start_frame)
        self.write_u32_le(base + _REC_END_FRAME, pad.end_frame)
        self.write_u32_le(base + _REC_LOOP_FRAME, pad.loop_frame)
        self.write_u8(base + _REC_VOLUME, pad.volume)
        self.write_u8(base + _REC_PAN, pad.pan)
        self.write_i8(base + _REC_PITCH, pad.pitch_semitones)
        self.write_i8(base + _REC_FINE, pad.fine_cents)

        # Read-modify-write flags so bits 6..7 (firmware v5+/DOOM OS) survive untouched
        existing_flags = self.read_u8(base + _REC_FLAGS)
        preserved_bits = existing_flags & (~_FLAG_KNOWN_MASK & 0xFF)
        new_bits = 0
        if pad.gate:
            new_bits |= _FLAG_GATE
        if pad.loop_mode == LoopMode.FORWARD:
            new_bits |= _FLAG_LOOP
        elif pad.loop_mode == LoopMode.PING_PONG:
            new_bits |= _FLAG_LOOP | _FLAG_PING_PONG
        if pad.reverse:
            new_bits |= _FLAG_REVERSE
        if pad.bpm_sync:
            new_bits |= _FLAG_BPM_SYNC
        if pad.vinyl_mode:
            new_bits |= _FLAG_VINYL_MODE
        self.write_u8(base + _REC_FLAGS, preserved_bits | new_bits)

        self.write_u8(base + _REC_MUTE_GROUP, pad.mute_group)
        self.write_u8(base + _REC_BUS_ROUTE, int(pad.bus_route))
        self.write_u8(base + _REC_ATTACK, pad.envelope.attack)
        self.write_u8(base + _REC_HOLD, pad.envelope.hold)
        self.write_u8(base + _REC_RELEASE, pad.envelope.release)
        self.write_bytes(base + _REC_NAME, _encode_ascii_fixed(pad.name, _REC_NAME_LEN))

    def to_project(self, *, project_number: int = 1) -> SPProject:
        pads = [self.read_pad(slot) for slot in range(TOTAL_PADS)]
        return SPProject(
            project_number=project_number,
            name=self.project_name or f"PROJECT_{project_number:02d}",
            bpm_hundredths=self.project_bpm_hundredths,
            bank_bpms=self.read_bank_bpms(),
            pads=pads,
            raw_padconf=self.to_bytes(),
        )

    def apply_project(self, project: SPProject, *, only_populated: bool = False) -> None:
        self.project_bpm_hundredths = project.bpm_hundredths
        self.project_name = project.name
        self.write_bank_bpms(project.bank_bpms)
        for pad in project.pads:
            if only_populated and not pad.populated:
                continue
            self.patch_pad(pad)

    def format_diff(self, other: PadConfOverlay | bytes | bytearray) -> str:
        return self.format_diff_report(other, field_resolver=describe_padconf_offset)


def save_padconf(
    path: Path,
    overlay: PadConfOverlay,
    *,
    dry_run: bool = True,
    confirm: bool = False,
) -> Path | None:
    """Safely persist PADCONF.BIN with dry_run=True default and .bak backup."""
    if dry_run or not confirm:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = create_timestamped_backup(path)
    path.write_bytes(overlay.to_bytes())
    return backup
