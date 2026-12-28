"""480-PPQN PTNnnnnn.BIN <-> Standard MIDI File (.mid) codec and OverlayBuffer."""

from __future__ import annotations

from pathlib import Path
import struct

from open404.core.constants import (
    BPM_HUNDREDTHS_DEFAULT,
    MAX_PATTERN_BARS,
    MIN_PATTERN_BARS,
    PPQN,
    PTN_DOOM_PLOCK_ID,
    PTN_FOOTER_BYTES,
    PTN_FOOTER_MAGIC,
    PTN_MOTION_CC_BASE_ID,
    PTN_NULL_ADVANCE_ID,
    PTN_PAD_BASE_ID,
    PTN_RECORD_BYTES,
    TICKS_PER_BAR_4_4,
    TOTAL_PADS,
    mode_a_to_pad,
    mode_b_to_pad,
    pad_slot_index,
    pad_to_mode_a,
    pad_to_mode_b,
)
from open404.core.models import MidiMode, PatternEvent, PatternSlot
from open404.formats.padconf import OverlayBuffer, create_timestamped_backup


def _pack_u24_be(value: int) -> bytes:
    clamped = max(0, min(0xFFFFFF, value))
    return bytes(((clamped >> 16) & 0xFF, (clamped >> 8) & 0xFF, clamped & 0xFF))


def _unpack_u24_be(raw: bytes) -> int:
    return (raw[0] << 16) | (raw[1] << 8) | raw[2]


def _encode_vlq(value: int) -> bytes:
    if value < 0:
        raise ValueError(f"VLQ value must be non-negative, got {value}")
    out = [value & 0x7F]
    value >>= 7
    while value > 0:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.reverse()
    return bytes(out)


def _decode_vlq(data: bytes, offset: int) -> tuple[int, int]:
    value = 0
    while True:
        if offset >= len(data):
            raise ValueError("Truncated VLQ in MIDI stream")
        byte = data[offset]
        offset += 1
        value = (value << 7) | (byte & 0x7F)
        if not (byte & 0x80):
            return value, offset


class PatternOverlay(OverlayBuffer):
    """Byte-preserving overlay over an existing PTNnnnnn.BIN binary file."""

    def __init__(self, raw: bytes | bytearray) -> None:
        if len(raw) < PTN_FOOTER_BYTES:
            raise ValueError(f"PTN file too short ({len(raw)} < {PTN_FOOTER_BYTES})")
        if raw[-PTN_FOOTER_BYTES : -PTN_FOOTER_BYTES + 2] != PTN_FOOTER_MAGIC:
            raise ValueError("Invalid PTN footer magic (expected 00 8C)")
        body_len = len(raw) - PTN_FOOTER_BYTES
        if body_len % PTN_RECORD_BYTES != 0:
            raise ValueError(f"PTN record body ({body_len}B) not aligned to {PTN_RECORD_BYTES}B")
        super().__init__(raw)

    @property
    def footer_offset(self) -> int:
        return len(self) - PTN_FOOTER_BYTES

    def read_footer(self) -> tuple[int, int, int, int, int, int]:
        bars, loop_start, loop_end, bpm_h, ts_num, ts_den = struct.unpack_from(
            "<HIIHBB", self.to_bytes(), self.footer_offset + 2
        )
        return bars, loop_start, loop_end, bpm_h, ts_num, ts_den

    def patch_footer(
        self,
        *,
        bars: int | None = None,
        loop_start_tick: int | None = None,
        loop_end_tick: int | None = None,
        bpm_hundredths: int | None = None,
        time_sig_num: int | None = None,
        time_sig_den: int | None = None,
    ) -> None:
        cur_bars, cur_ls, cur_le, cur_bpm, cur_num, cur_den = self.read_footer()
        packed = struct.pack(
            "<HIIHBB",
            cur_bars if bars is None else bars,
            cur_ls if loop_start_tick is None else loop_start_tick,
            cur_le if loop_end_tick is None else loop_end_tick,
            cur_bpm if bpm_hundredths is None else bpm_hundredths,
            cur_num if time_sig_num is None else time_sig_num,
            cur_den if time_sig_den is None else time_sig_den,
        )
        self.write_bytes(self.footer_offset + 2, packed)

    def decode(self, slot_index: int = 0) -> PatternSlot:
        return decode_pattern_bin(self.to_bytes(), slot_index=slot_index)


def encode_pattern_bin(pattern: PatternSlot) -> bytes:
    """Serialize a PatternSlot into 8-byte event records + 16-byte 0x008C footer."""
    records: list[bytes] = []
    sorted_events = sorted(
        pattern.events,
        key=lambda ev: (ev.tick, 0 if ev.is_note_event else 1),
    )
    prev_tick = 0
    for ev in sorted_events:
        delta = ev.tick - prev_tick
        while delta > 0xFFFF:
            records.append(struct.pack("<HBB", 0xFFFF, PTN_NULL_ADVANCE_ID, 0) + b"\x00\x00\x00\x00")
            delta -= 0xFFFF
        prev_tick = ev.tick

        if ev.is_note_event:
            assert ev.slot_index is not None
            pad_id = PTN_PAD_BASE_ID + ev.slot_index
            vel = max(1, min(127, ev.velocity))
            micro = ev.micro_offset & 0xFF
            dur_bytes = _pack_u24_be(ev.duration_ticks)
            records.append(struct.pack("<HBBB", delta, pad_id, vel, micro) + dur_bytes)
            for param_id, param_val in sorted(ev.plocks.items()):
                records.append(
                    struct.pack(
                        "<HBBBBBB",
                        0,
                        PTN_DOOM_PLOCK_ID,
                        0,
                        param_id & 0xFF,
                        param_val & 0xFF,
                        0,
                        0,
                    )
                )
        else:
            assert ev.bus_channel is not None and ev.cc_number is not None and ev.cc_value is not None
            type_byte = PTN_MOTION_CC_BASE_ID + ev.bus_channel
            records.append(
                struct.pack(
                    "<HBBBBBB",
                    delta,
                    type_byte,
                    0,  # velocity=0 unambiguously marks non-note control events
                    ev.cc_number & 0x7F,
                    ev.cc_value & 0x7F,
                    0,
                    0,
                )
            )

    bars = max(MIN_PATTERN_BARS, min(MAX_PATTERN_BARS, pattern.bars))
    loop_end = pattern.loop_end_tick or bars * TICKS_PER_BAR_4_4
    bpm_h = pattern.bpm_hundredths or BPM_HUNDREDTHS_DEFAULT
    footer = PTN_FOOTER_MAGIC + struct.pack(
        "<HIIHBB",
        bars,
        max(0, pattern.loop_start_tick),
        loop_end,
        bpm_h,
        pattern.time_sig_num,
        pattern.time_sig_den,
    )
    return b"".join(records) + footer


def decode_pattern_bin(data: bytes, *, slot_index: int = 0) -> PatternSlot:
    """Parse a PTNnnnnn.BIN byte buffer back into a PatternSlot."""
    overlay = PatternOverlay(data)
    bars, loop_start, loop_end, bpm_h, ts_num, ts_den = overlay.read_footer()
    body = data[: overlay.footer_offset]

    events: list[PatternEvent] = []
    cur_tick = 0
    for off in range(0, len(body), PTN_RECORD_BYTES):
        rec = body[off : off + PTN_RECORD_BYTES]
        delta, type_byte, vel_byte, b4 = struct.unpack_from("<HBBB", rec, 0)
        cur_tick += delta

        # Special control records ALWAYS carry velocity == 0 to avoid colliding with
        # Bank F Pad 2 (slot 81 => 0x2F + 81 == 0x80).
        if vel_byte == 0:
            if type_byte == PTN_NULL_ADVANCE_ID:
                continue
            if PTN_MOTION_CC_BASE_ID <= type_byte <= PTN_MOTION_CC_BASE_ID + 4:
                bus_ch = type_byte - PTN_MOTION_CC_BASE_ID
                cc_num = b4 & 0x7F
                cc_val = rec[5] & 0x7F
                events.append(
                    PatternEvent(
                        tick=cur_tick,
                        bus_channel=bus_ch,
                        cc_number=cc_num,
                        cc_value=cc_val,
                    )
                )
                continue
            if type_byte == PTN_DOOM_PLOCK_ID and events:
                events[-1].plocks[b4] = rec[5]
                continue
            continue

        pad_slot = type_byte - PTN_PAD_BASE_ID
        if not (0 <= pad_slot < TOTAL_PADS):
            continue
        micro_offset = struct.unpack("<b", bytes((b4,)))[0]
        duration = max(1, _unpack_u24_be(rec[5:8]))
        events.append(
            PatternEvent(
                tick=cur_tick,
                slot_index=pad_slot,
                velocity=min(127, vel_byte),
                duration_ticks=duration,
                micro_offset=micro_offset,
            )
        )

    safe_bars = max(MIN_PATTERN_BARS, min(MAX_PATTERN_BARS, bars or 1))
    return PatternSlot(
        slot_index=slot_index,
        bars=safe_bars,
        bpm_hundredths=bpm_h or BPM_HUNDREDTHS_DEFAULT,
        loop_start_tick=loop_start,
        loop_end_tick=loop_end or safe_bars * TICKS_PER_BAR_4_4,
        time_sig_num=ts_num or 4,
        time_sig_den=ts_den or 4,
        events=events,
    )


def _pad_to_midi(slot_idx: int, mode: MidiMode) -> tuple[int, int]:
    bank_idx, pad_idx = divmod(slot_idx, 16)
    if mode == MidiMode.MODE_A:
        return pad_to_mode_a(bank_idx, pad_idx)
    return pad_to_mode_b(bank_idx, pad_idx)


def _midi_to_pad(wire_ch: int, note: int, mode: MidiMode) -> int | None:
    res = mode_a_to_pad(wire_ch, note) if mode == MidiMode.MODE_A else mode_b_to_pad(wire_ch, note)
    if res is None:
        return None
    return pad_slot_index(res[0], res[1])


def _wrap_smf_track(events: list[tuple[int, int, bytes]]) -> bytes:
    """Sort (tick, order, payload) tuples and encode as an MTrk chunk."""
    events.sort(key=lambda item: (item[0], item[1]))
    body = bytearray()
    prev_tick = 0
    for tick, _order, payload in events:
        body.extend(_encode_vlq(max(0, tick - prev_tick)))
        body.extend(payload)
        prev_tick = tick
    body.extend(b"\x00\xFF\x2F\x00")  # End of Track
    return b"MTrk" + struct.pack(">I", len(body)) + bytes(body)


def pattern_to_smf_bytes(
    pattern: PatternSlot,
    *,
    mode: MidiMode = MidiMode.MODE_B,
) -> bytes:
    """Convert a 480-PPQN PatternSlot into a Standard MIDI File (Format 1)."""
    # Track 0: tempo & time signature meta track
    bpm = max(40.0, min(200.0, pattern.bpm))
    mpqn = int(round(60_000_000.0 / bpm))
    den_pow = max(0, pattern.time_sig_den.bit_length() - 1)
    meta_events: list[tuple[int, int, bytes]] = [
        (0, 0, b"\xFF\x51\x03" + _pack_u24_be(mpqn)),
        (0, 1, bytes((0xFF, 0x58, 0x04, pattern.time_sig_num, den_pow, 24, 8))),
        (
            0,
            2,
            b"\xFF\x03"
            + _encode_vlq(len(f"OPEN404_PTN_{pattern.label}"))
            + f"OPEN404_PTN_{pattern.label}".encode("ascii"),
        ),
    ]
    note_events: list[tuple[int, int, bytes]] = []
    cc_events: list[tuple[int, int, bytes]] = []

    for ev in pattern.events:
        if ev.is_note_event:
            assert ev.slot_index is not None
            wire_ch, note = _pad_to_midi(ev.slot_index, mode)
            note_events.append((ev.tick, 2, bytes((0x90 | wire_ch, note, ev.velocity))))
            note_events.append((ev.tick + ev.duration_ticks, 0, bytes((0x80 | wire_ch, note, 0))))
            if ev.plocks:
                text = f"PLOCK:{ev.slot_index}:" + ",".join(
                    f"{k}={v}" for k, v in sorted(ev.plocks.items())
                )
                raw_txt = text.encode("ascii")
                meta_events.append((ev.tick, 3, b"\xFF\x01" + _encode_vlq(len(raw_txt)) + raw_txt))
        else:
            assert ev.bus_channel is not None and ev.cc_number is not None and ev.cc_value is not None
            cc_events.append(
                (ev.tick, 1, bytes((0xB0 | ev.bus_channel, ev.cc_number, ev.cc_value)))
            )

    tracks = [_wrap_smf_track(meta_events), _wrap_smf_track(note_events)]
    if cc_events:
        tracks.append(_wrap_smf_track(cc_events))
    header = b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), PPQN)
    return header + b"".join(tracks)


def smf_bytes_to_pattern(
    data: bytes,
    *,
    slot_index: int = 0,
    mode: MidiMode = MidiMode.MODE_B,
) -> PatternSlot:
    """Decode a Format 0 or Format 1 SMF (.mid) byte buffer into a PatternSlot."""
    if len(data) < 14 or data[0:4] != b"MThd":
        raise ValueError("Invalid SMF header (expected MThd)")
    hdr_len, _fmt, num_tracks, division = struct.unpack_from(">IHHH", data, 4)
    if division & 0x8000:
        raise ValueError("SMPTE time division is not supported; expected PPQN")
    scale = PPQN / float(division) if division > 0 else 1.0

    pos = 8 + hdr_len
    bpm_h = BPM_HUNDREDTHS_DEFAULT
    ts_num = 4
    ts_den = 4
    max_tick = TICKS_PER_BAR_4_4
    active_notes: dict[tuple[int, int], list[tuple[int, int]]] = {}
    events: list[PatternEvent] = []
    plock_markers: list[tuple[int, int, dict[int, int]]] = []

    for _track_idx in range(num_tracks):
        if pos + 8 > len(data) or data[pos : pos + 4] != b"MTrk":
            break
        track_len = struct.unpack_from(">I", data, pos + 4)[0]
        t_pos = pos + 8
        t_end = min(len(data), t_pos + track_len)
        pos = t_end
        cur_tick = 0
        running_status = 0

        while t_pos < t_end:
            delta, t_pos = _decode_vlq(data, t_pos)
            cur_tick += delta
            scaled_tick = int(round(cur_tick * scale))
            if scaled_tick > max_tick:
                max_tick = scaled_tick
            if t_pos >= t_end:
                break
            status = data[t_pos]
            if status & 0x80:
                t_pos += 1
                if status < 0xF0:
                    running_status = status
            else:
                status = running_status

            if status == 0xFF:
                if t_pos >= t_end:
                    break
                meta_type = data[t_pos]
                t_pos += 1
                meta_len, t_pos = _decode_vlq(data, t_pos)
                meta_data = data[t_pos : t_pos + meta_len]
                t_pos += meta_len
                if meta_type == 0x51 and len(meta_data) == 3:
                    mpqn = _unpack_u24_be(meta_data)
                    if mpqn > 0:
                        bpm_h = int(round((60_000_000.0 / mpqn) * 100.0))
                elif meta_type == 0x58 and len(meta_data) >= 2:
                    ts_num = meta_data[0]
                    ts_den = 1 << meta_data[1]
                elif meta_type == 0x01:
                    txt = meta_data.decode("ascii", errors="ignore")
                    if txt.startswith("PLOCK:"):
                        parts = txt.split(":", 2)
                        if len(parts) == 3:
                            p_slot = int(parts[1])
                            p_map: dict[int, int] = {}
                            for pair in parts[2].split(","):
                                if "=" in pair:
                                    k_s, v_s = pair.split("=", 1)
                                    p_map[int(k_s)] = int(v_s)
                            plock_markers.append((scaled_tick, p_slot, p_map))
            elif status in (0xF0, 0xF7):
                sx_len, t_pos = _decode_vlq(data, t_pos)
                t_pos += sx_len
            else:
                msg_type = status & 0xF0
                wire_ch = status & 0x0F
                if msg_type in (0xC0, 0xD0):
                    t_pos += 1
                    continue
                if t_pos + 2 > t_end:
                    break
                d1 = data[t_pos]
                d2 = data[t_pos + 1]
                t_pos += 2
                if msg_type == 0x90 and d2 > 0:
                    active_notes.setdefault((wire_ch, d1), []).append((scaled_tick, d2))
                elif msg_type == 0x80 or (msg_type == 0x90 and d2 == 0):
                    stack = active_notes.get((wire_ch, d1))
                    if stack:
                        start_tick, vel = stack.pop(0)
                        pad_slot = _midi_to_pad(wire_ch, d1, mode)
                        if pad_slot is not None:
                            events.append(
                                PatternEvent(
                                    tick=start_tick,
                                    slot_index=pad_slot,
                                    velocity=vel,
                                    duration_ticks=max(1, scaled_tick - start_tick),
                                )
                            )
                elif msg_type == 0xB0 and 0 <= wire_ch < 5:
                    events.append(
                        PatternEvent(
                            tick=scaled_tick,
                            bus_channel=wire_ch,
                            cc_number=d1,
                            cc_value=d2,
                        )
                    )

    # Flush dangling active notes with a default 1/16th gate
    for (wire_ch, note), stack in active_notes.items():
        pad_slot = _midi_to_pad(wire_ch, note, mode)
        if pad_slot is None:
            continue
        for start_tick, vel in stack:
            events.append(
                PatternEvent(
                    tick=start_tick,
                    slot_index=pad_slot,
                    velocity=vel,
                    duration_ticks=PPQN // 4,
                )
            )

    if plock_markers:
        for m_tick, m_slot, m_map in plock_markers:
            for ev in events:
                if ev.is_note_event and ev.tick == m_tick and ev.slot_index == m_slot:
                    ev.plocks.update(m_map)
                    break

    bars = max(
        MIN_PATTERN_BARS,
        min(MAX_PATTERN_BARS, (max_tick + TICKS_PER_BAR_4_4 - 1) // TICKS_PER_BAR_4_4),
    )
    events.sort(key=lambda ev: (ev.tick, 0 if ev.is_note_event else 1))
    return PatternSlot(
        slot_index=slot_index,
        bars=bars,
        bpm_hundredths=bpm_h,
        loop_start_tick=0,
        loop_end_tick=bars * TICKS_PER_BAR_4_4,
        time_sig_num=ts_num,
        time_sig_den=ts_den,
        events=events,
    )


def save_pattern_bin(
    path: Path,
    pattern: PatternSlot,
    *,
    dry_run: bool = True,
    confirm: bool = False,
) -> Path | None:
    """Safely write PTNnnnnn.BIN with dry_run=True default and .bak backup."""
    if dry_run or not confirm:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = create_timestamped_backup(path)
    path.write_bytes(encode_pattern_bin(pattern))
    return backup


def save_pattern_smf(
    path: Path,
    pattern: PatternSlot,
    *,
    mode: MidiMode = MidiMode.MODE_B,
    dry_run: bool = True,
    confirm: bool = False,
) -> Path | None:
    """Safely write a .mid file with dry_run=True default and .bak backup."""
    if dry_run or not confirm:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = create_timestamped_backup(path)
    path.write_bytes(pattern_to_smf_bytes(pattern, mode=mode))
    return backup
