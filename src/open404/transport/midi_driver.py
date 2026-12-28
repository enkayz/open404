"""MIDI Mode A/B pad router, Ch 1-5 FX Bus state engine, and EFX Grab cache."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from open404.core.constants import (
    BUS_WIRE_CHANNELS,
    CHROMATIC_ROOT_NOTE,
    CHROMATIC_WIRE_CHANNEL,
    FX_CC_CTRL1,
    FX_CC_CTRL2,
    FX_CC_CTRL3,
    FX_CC_CTRL4,
    FX_CC_CTRL5,
    FX_CC_CTRL6,
    FX_CC_GRAB,
    FX_CC_SELECT,
    VOCODER_WIRE_CHANNEL,
    mode_a_to_pad,
    mode_b_to_pad,
    pad_slot_index,
    pad_to_mode_a,
    pad_to_mode_b,
)
from open404.core.models import BusFXState, MidiMode


@runtime_checkable
class MidiTransportProtocol(Protocol):
    """Protocol implemented by both in-memory test mocks and mido/rtmidi adapters."""

    def send_raw(self, message: bytes) -> None:
        raise NotImplementedError("Subclasses must implement send_raw")

    def close(self) -> None:
        raise NotImplementedError("Subclasses must implement close")


class InMemoryMidiTransport:
    """Deterministic in-memory MIDI transport for unit tests and dry-run previews."""

    def __init__(self) -> None:
        self.sent: list[bytes] = []
        self.closed: bool = False

    def send_raw(self, message: bytes) -> None:
        self.sent.append(bytes(message))

    def send_note_on(self, wire_channel: int, note: int, velocity: int) -> None:
        self.send_raw(bytes((0x90 | (wire_channel & 0x0F), note & 0x7F, velocity & 0x7F)))

    def send_cc(self, wire_channel: int, cc_number: int, value: int) -> None:
        self.send_raw(bytes((0xB0 | (wire_channel & 0x0F), cc_number & 0x7F, value & 0x7F)))

    def close(self) -> None:
        self.closed = True


class MidoRtMidiTransport:
    """Lazy-imported mido / python-rtmidi live MIDI output adapter."""

    def __init__(self, port_name: str | None = None) -> None:
        try:
            import mido  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "Optional dependency 'mido' (+ 'python-rtmidi') is required for live MIDI I/O. "
                "Install with: pip install 'open404-live[transport]'"
            ) from exc
        self._mido = mido
        self._port = mido.open_output(port_name) if port_name else mido.open_output()

    def send_raw(self, message: bytes) -> None:
        msg = self._mido.Message.from_bytes(list(message))
        self._port.send(msg)

    def close(self) -> None:
        self._port.close()


@dataclass(frozen=True, slots=True)
class RoutedMidiEvent:
    """Decoded result of routing an incoming MIDI note message."""

    kind: str  # "pad", "chromatic", "vocoder", or "unmapped"
    wire_channel: int
    note: int
    velocity: int
    slot_index: int | None = None
    bank_index: int | None = None
    pad_index: int | None = None
    chromatic_semitone: int | None = None


class SP404MidiEngine:
    """Stateful router for Mode A/B pads, Ch 1-5 FX buses, and EFX Grab cache."""

    def __init__(
        self,
        transport: MidiTransportProtocol,
        *,
        mode: MidiMode = MidiMode.MODE_A,
        mode_b_ch_offset: int = 0,
        mode_b_note_offset: int = 36,
    ) -> None:
        self.transport = transport
        self.mode = mode
        self.mode_b_ch_offset = mode_b_ch_offset
        self.mode_b_note_offset = mode_b_note_offset
        self.buses: dict[int, BusFXState] = {
            ch: BusFXState(wire_channel=ch) for ch in BUS_WIRE_CHANNELS
        }
        self._grab_cache: dict[int, BusFXState] = {}

    def pad_to_midi(self, bank_idx: int, pad_idx: int, *, mode: MidiMode | None = None) -> tuple[int, int]:
        active = mode or self.mode
        if active == MidiMode.MODE_A:
            return pad_to_mode_a(bank_idx, pad_idx)
        return pad_to_mode_b(
            bank_idx,
            pad_idx,
            ch_offset=self.mode_b_ch_offset,
            note_offset=self.mode_b_note_offset,
        )

    def midi_to_pad(
        self,
        wire_channel: int,
        note: int,
        *,
        mode: MidiMode | None = None,
    ) -> tuple[int, int] | None:
        active = mode or self.mode
        if active == MidiMode.MODE_A:
            return mode_a_to_pad(wire_channel, note)
        return mode_b_to_pad(
            wire_channel,
            note,
            ch_offset=self.mode_b_ch_offset,
            note_offset=self.mode_b_note_offset,
        )

    def translate_pad_address(
        self,
        wire_channel: int,
        note: int,
        *,
        src_mode: MidiMode,
        dst_mode: MidiMode,
    ) -> tuple[int, int] | None:
        """Translate a pad (wire_channel, note) directly between Mode A and Mode B."""
        pad = self.midi_to_pad(wire_channel, note, mode=src_mode)
        if pad is None:
            return None
        return self.pad_to_midi(pad[0], pad[1], mode=dst_mode)

    def route_incoming_note(self, wire_channel: int, note: int, velocity: int) -> RoutedMidiEvent:
        """Classify an incoming MIDI note into pad, chromatic, vocoder, or unmapped."""
        if wire_channel == CHROMATIC_WIRE_CHANNEL:
            return RoutedMidiEvent(
                kind="chromatic",
                wire_channel=wire_channel,
                note=note,
                velocity=velocity,
                chromatic_semitone=note - CHROMATIC_ROOT_NOTE,
            )
        if wire_channel == VOCODER_WIRE_CHANNEL:
            return RoutedMidiEvent(
                kind="vocoder",
                wire_channel=wire_channel,
                note=note,
                velocity=velocity,
            )
        pad = self.midi_to_pad(wire_channel, note)
        if pad is not None:
            bank_idx, pad_idx = pad
            return RoutedMidiEvent(
                kind="pad",
                wire_channel=wire_channel,
                note=note,
                velocity=velocity,
                slot_index=pad_slot_index(bank_idx, pad_idx),
                bank_index=bank_idx,
                pad_index=pad_idx,
            )
        return RoutedMidiEvent(
            kind="unmapped",
            wire_channel=wire_channel,
            note=note,
            velocity=velocity,
        )

    def trigger_pad(self, bank_idx: int, pad_idx: int, velocity: int = 100) -> tuple[int, int]:
        """Transmit Note On for the given bank/pad using the active MIDI mode."""
        wire_ch, note = self.pad_to_midi(bank_idx, pad_idx)
        vel = max(1, min(127, velocity))
        self.transport.send_raw(bytes((0x90 | wire_ch, note, vel)))
        return wire_ch, note

    def set_bus_effect(self, bus_channel: int, effect_id: int) -> None:
        """Update Bus 1-4 / Input FX selection (CC 83) and transmit over MIDI."""
        state = self._require_bus(bus_channel)
        state.apply_cc(FX_CC_SELECT, effect_id)
        self.transport.send_raw(bytes((0xB0 | bus_channel, FX_CC_SELECT, state.effect_id)))

    def set_bus_ctrl(self, bus_channel: int, ctrl_index: int, value: int) -> None:
        """Update one of CTRL 1-6 (CC 16-18, 80-82) and emit the corresponding CC."""
        cc_map = {
            1: FX_CC_CTRL1,
            2: FX_CC_CTRL2,
            3: FX_CC_CTRL3,
            4: FX_CC_CTRL4,
            5: FX_CC_CTRL5,
            6: FX_CC_CTRL6,
        }
        if ctrl_index not in cc_map:
            raise ValueError(f"ctrl_index must be 1..6, got {ctrl_index}")
        state = self._require_bus(bus_channel)
        cc_num = cc_map[ctrl_index]
        clamped = max(0, min(127, value))
        state.apply_cc(cc_num, clamped)
        self.transport.send_raw(bytes((0xB0 | bus_channel, cc_num, clamped)))

    def handle_incoming_cc(self, wire_channel: int, cc_number: int, value: int) -> bool:
        """Track hardware-originated FX Bus and EFX Grab CC changes."""
        if wire_channel not in self.buses:
            return False
        state = self.buses[wire_channel]
        if cc_number == FX_CC_GRAB:
            if value >= 64:
                self.engage_efx_grab(wire_channel, emit_midi=False)
            else:
                self.release_efx_grab(wire_channel, emit_midi=False)
            return True
        return state.apply_cc(cc_number, value)

    def engage_efx_grab(
        self,
        bus_channel: int,
        *,
        grab_effect_id: int | None = None,
        ctrl_overrides: dict[int, int] | None = None,
        emit_midi: bool = True,
    ) -> BusFXState:
        """Cache current bus state before applying momentary EFX Grab modulation."""
        state = self._require_bus(bus_channel)
        if not state.grab_active:
            self._grab_cache[bus_channel] = state.snapshot()
            state.grab_active = True
            if emit_midi:
                self.transport.send_raw(bytes((0xB0 | bus_channel, FX_CC_GRAB, 127)))
        if grab_effect_id is not None:
            state.apply_cc(FX_CC_SELECT, grab_effect_id)
            if emit_midi:
                self.transport.send_raw(bytes((0xB0 | bus_channel, FX_CC_SELECT, state.effect_id)))
        if ctrl_overrides:
            for ctrl_idx, val in sorted(ctrl_overrides.items()):
                if emit_midi:
                    self.set_bus_ctrl(bus_channel, ctrl_idx, val)
                else:
                    cc_num = (FX_CC_CTRL1, FX_CC_CTRL2, FX_CC_CTRL3, FX_CC_CTRL4, FX_CC_CTRL5, FX_CC_CTRL6)[ctrl_idx - 1]
                    state.apply_cc(cc_num, val)
        return state.snapshot()

    def release_efx_grab(self, bus_channel: int, *, emit_midi: bool = True) -> BusFXState:
        """Restore the pre-grab FX algorithm and all 6 knob positions cleanly."""
        state = self._require_bus(bus_channel)
        cached = self._grab_cache.pop(bus_channel, None)
        if cached is not None:
            state.effect_id = cached.effect_id
            state.ctrl1 = cached.ctrl1
            state.ctrl2 = cached.ctrl2
            state.ctrl3 = cached.ctrl3
            state.ctrl4 = cached.ctrl4
            state.ctrl5 = cached.ctrl5
            state.ctrl6 = cached.ctrl6
        state.grab_active = False
        if emit_midi:
            self.transport.send_raw(bytes((0xB0 | bus_channel, FX_CC_GRAB, 0)))
            for cc_num, val in state.as_cc_map().items():
                self.transport.send_raw(bytes((0xB0 | bus_channel, cc_num, val)))
        return state.snapshot()

    def _require_bus(self, bus_channel: int) -> BusFXState:
        if bus_channel not in self.buses:
            raise ValueError(f"bus_channel must be in {BUS_WIRE_CHANNELS}, got {bus_channel}")
        return self.buses[bus_channel]
