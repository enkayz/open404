"""Drift-compensated Ableton Link -> 24 PPQN Idle-Safe MIDI Clock + Asyncio OSC server."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import struct
import time
from typing import Any, Protocol, runtime_checkable

from open404.core.constants import (
    MIDI_CLOCK_PPQN,
    MIDI_START,
    MIDI_STOP,
    MIDI_TIMING_CLOCK,
)
from open404.transport.midi_driver import MidiTransportProtocol, SP404MidiEngine


@dataclass(slots=True)
class LinkState:
    """Snapshot of Ableton Link tempo, beat phase, and transport state."""

    tempo: float
    beat: float
    phase: float
    is_playing: bool
    quantum: float = 4.0


@runtime_checkable
class LinkSourceProtocol(Protocol):
    """Protocol abstracting aalink or deterministic in-memory Link simulation."""

    def capture_state(self, now_s: float) -> LinkState:
        raise NotImplementedError("Subclasses must implement capture_state")


class SimulatedLinkSession:
    """Deterministic monotonic Link session for drift tests and standalone use."""

    def __init__(self, *, tempo: float = 120.0, quantum: float = 4.0) -> None:
        self.tempo = float(tempo)
        self.quantum = float(quantum)
        self.is_playing: bool = False
        self._origin_s: float | None = None
        self._origin_beat: float = 0.0

    def set_playing(self, playing: bool, now_s: float) -> None:
        cur = self.capture_state(now_s)
        self._origin_s = now_s
        self._origin_beat = cur.beat
        self.is_playing = bool(playing)

    def set_tempo(self, tempo: float, now_s: float) -> None:
        cur = self.capture_state(now_s)
        self._origin_s = now_s
        self._origin_beat = cur.beat
        self.tempo = max(40.0, min(200.0, float(tempo)))

    def capture_state(self, now_s: float) -> LinkState:
        if self._origin_s is None:
            self._origin_s = now_s
        dt = max(0.0, now_s - self._origin_s)
        beat = self._origin_beat + dt * (self.tempo / 60.0)
        phase = beat % self.quantum
        return LinkState(
            tempo=self.tempo,
            beat=beat,
            phase=phase,
            is_playing=self.is_playing,
            quantum=self.quantum,
        )


class AALinkAdapter:
    """Lazy-imported `aalink` wrapper bridging live Ableton Link peers."""

    def __init__(self, *, bpm: float = 120.0, quantum: float = 4.0) -> None:
        try:
            import aalink  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "Optional dependency 'aalink' is required for live Ableton Link sync. "
                "Install with: pip install 'open404-live[transport]'"
            ) from exc
        self._link = aalink.Link(bpm, asyncio.get_event_loop())
        self._link.enabled = True
        self._quantum = float(quantum)

    def capture_state(self, now_s: float) -> LinkState:
        _unused = now_s
        beat = float(self._link.beat)
        return LinkState(
            tempo=float(self._link.tempo),
            beat=beat,
            phase=beat % self._quantum,
            is_playing=bool(getattr(self._link, "playing", False)),
            quantum=self._quantum,
        )


# ---- Pure-Python OSC 1.0 Binary Codec (no external dependency required) ----

def _pad_osc_bytes(raw: bytes) -> bytes:
    rem = len(raw) % 4
    return raw if rem == 0 else raw + (b"\x00" * (4 - rem))


def encode_osc_message(address: str, *args: int | float | str) -> bytes:
    """Encode an OSC 1.0 message supporting int32 ('i'), float32 ('f'), and string ('s')."""
    if not address.startswith("/"):
        raise ValueError(f"OSC address must start with '/', got {address!r}")
    addr_bytes = _pad_osc_bytes(address.encode("ascii") + b"\x00")
    tags = [","]
    payload = bytearray()
    for arg in args:
        if isinstance(arg, bool):
            tags.append("i")
            payload.extend(struct.pack(">i", 1 if arg else 0))
        elif isinstance(arg, int):
            tags.append("i")
            payload.extend(struct.pack(">i", arg))
        elif isinstance(arg, float):
            tags.append("f")
            payload.extend(struct.pack(">f", arg))
        elif isinstance(arg, str):
            tags.append("s")
            payload.extend(_pad_osc_bytes(arg.encode("utf-8") + b"\x00"))
        else:
            raise TypeError(f"Unsupported OSC argument type: {type(arg).__name__}")
    tag_bytes = _pad_osc_bytes("".join(tags).encode("ascii") + b"\x00")
    return addr_bytes + tag_bytes + bytes(payload)


def decode_osc_packet(packet: bytes) -> tuple[str, list[Any]]:
    """Decode an OSC 1.0 binary message into (address, args)."""
    nul_idx = packet.find(b"\x00")
    if nul_idx < 0:
        raise ValueError("Invalid OSC packet: missing address terminator")
    address = packet[:nul_idx].decode("ascii")
    pos = (nul_idx + 4) & ~3
    if pos >= len(packet) or packet[pos : pos + 1] != b",":
        return address, []
    tag_nul = packet.find(b"\x00", pos)
    if tag_nul < 0:
        raise ValueError("Invalid OSC packet: missing typetag terminator")
    typetags = packet[pos + 1 : tag_nul].decode("ascii")
    pos = (tag_nul + 4) & ~3
    args: list[Any] = []
    for tag in typetags:
        if tag == "i":
            args.append(struct.unpack_from(">i", packet, pos)[0])
            pos += 4
        elif tag == "f":
            args.append(struct.unpack_from(">f", packet, pos)[0])
            pos += 4
        elif tag == "s":
            end_s = packet.find(b"\x00", pos)
            if end_s < 0:
                raise ValueError("Invalid OSC packet: unterminated string arg")
            args.append(packet[pos:end_s].decode("utf-8"))
            pos = (end_s + 4) & ~3
        else:
            raise ValueError(f"Unsupported OSC type tag: {tag!r}")
    return address, args


# ---- Drift-Compensated 24 PPQN Idle-Safe Clock Generator ----

class IdleSafeClockEngine:
    """Monotonic phase-locked 24 PPQN MIDI clock engine with zero cumulative drift.

    Even while Link transport is idle/stopped, the engine continues streaming
    steady `0xF8` Timing Clock pulses so hardware slaves stay tempo-locked
    without falling back to internal project BPM.
    """

    def __init__(
        self,
        midi_transport: MidiTransportProtocol,
        link_source: LinkSourceProtocol,
        *,
        idle_safe: bool = True,
    ) -> None:
        self.midi_transport = midi_transport
        self.link_source = link_source
        self.idle_safe = bool(idle_safe)
        self._last_tick_index: int | None = None
        self._was_playing: bool = False
        self._pending_quantized_start: bool = False
        self._last_beat: float = 0.0
        self.clocks_sent: int = 0
        self.starts_sent: int = 0
        self.stops_sent: int = 0

    def step(self, now_s: float) -> list[int]:
        """Advance clock to monotonic timestamp `now_s` and return emitted status bytes."""
        state = self.link_source.capture_state(now_s)
        emitted: list[int] = []

        if state.is_playing and not self._was_playing:
            self._pending_quantized_start = True
        elif not state.is_playing and self._was_playing:
            self._pending_quantized_start = False
            self.midi_transport.send_raw(bytes((MIDI_STOP,)))
            self.stops_sent += 1
            emitted.append(MIDI_STOP)
        self._was_playing = state.is_playing

        tick_index = int(state.beat * MIDI_CLOCK_PPQN)
        if self._last_tick_index is None:
            self._last_tick_index = tick_index - 1

        if tick_index > self._last_tick_index:
            for t in range(self._last_tick_index + 1, tick_index + 1):
                if self._pending_quantized_start:
                    tick_beat = t / float(MIDI_CLOCK_PPQN)
                    quantum_ticks = int(round(state.quantum * MIDI_CLOCK_PPQN))
                    if quantum_ticks > 0 and (t % quantum_ticks == 0 or tick_beat <= state.phase):
                        self.midi_transport.send_raw(bytes((MIDI_START,)))
                        self.starts_sent += 1
                        emitted.append(MIDI_START)
                        self._pending_quantized_start = False
                if state.is_playing or self.idle_safe:
                    self.midi_transport.send_raw(bytes((MIDI_TIMING_CLOCK,)))
                    self.clocks_sent += 1
                    emitted.append(MIDI_TIMING_CLOCK)
            self._last_tick_index = tick_index
        self._last_beat = state.beat
        return emitted

    def next_pulse_delay(self, now_s: float) -> float:
        """Return seconds until the next phase-locked 24 PPQN tick boundary."""
        state = self.link_source.capture_state(now_s)
        current_tick = (
            self._last_tick_index
            if self._last_tick_index is not None
            else int(state.beat * MIDI_CLOCK_PPQN)
        )
        next_beat = (current_tick + 1) / float(MIDI_CLOCK_PPQN)
        delta_beats = max(0.0, next_beat - state.beat)
        return delta_beats * (60.0 / max(1.0, state.tempo))


# ---- Asyncio UDP OSC Server + Clock Loop ----

class _OSCDatagramProtocol(asyncio.DatagramProtocol):
    def __init__(self, daemon: Open404BridgeDaemon) -> None:
        self._daemon = daemon

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        _unused = addr
        try:
            address, args = decode_osc_packet(data)
        except ValueError:
            return None
        self._daemon.handle_osc_message(address, args)


class Open404BridgeDaemon:
    """Asyncio bridge daemon combining IdleSafeClockEngine and OSC control server."""

    def __init__(
        self,
        midi_engine: SP404MidiEngine,
        link_source: LinkSourceProtocol,
        *,
        osc_host: str = "127.0.0.1",
        osc_port: int = 9000,
        idle_safe: bool = True,
    ) -> None:
        self.midi_engine = midi_engine
        self.link_source = link_source
        self.osc_host = osc_host
        self.osc_port = osc_port
        self.clock = IdleSafeClockEngine(
            midi_engine.transport,
            link_source,
            idle_safe=idle_safe,
        )
        self.osc_messages_handled: list[tuple[str, list[Any]]] = []
        self._stop_event = asyncio.Event()
        self._transport: asyncio.DatagramTransport | None = None

    def handle_osc_message(self, address: str, args: list[Any]) -> str:
        """Dispatch OSC addresses into SP404MidiEngine and Link state.

        Supported routes:
          - /sp404/bus/<1..5>/fx <effect_id:int>
          - /sp404/bus/<1..5>/ctrl/<1..6> <value:int>
          - /sp404/bus/<1..5>/grab <0|1>
          - /sp404/pad/<0..9>/<0..15> <velocity:int>
          - /sp404/tempo <bpm:float>
          - /sp404/transport <0|1>
        """
        self.osc_messages_handled.append((address, list(args)))
        parts = [p for p in address.strip("/").split("/") if p]
        if len(parts) < 2 or parts[0] != "sp404":
            return "ignored"

        if parts[1] == "bus" and len(parts) >= 4:
            bus_ch = int(parts[2]) - 1
            action = parts[3]
            if action == "fx" and args:
                self.midi_engine.set_bus_effect(bus_ch, int(args[0]))
                return f"bus:{bus_ch}:fx:{int(args[0])}"
            if action == "ctrl" and len(parts) == 5 and args:
                ctrl_idx = int(parts[4])
                self.midi_engine.set_bus_ctrl(bus_ch, ctrl_idx, int(args[0]))
                return f"bus:{bus_ch}:ctrl{ctrl_idx}:{int(args[0])}"
            if action == "grab" and args:
                if int(args[0]) != 0:
                    self.midi_engine.engage_efx_grab(bus_ch)
                    return f"bus:{bus_ch}:grab:on"
                self.midi_engine.release_efx_grab(bus_ch)
                return f"bus:{bus_ch}:grab:off"

        if parts[1] == "pad" and len(parts) == 4 and args:
            bank_idx = int(parts[2])
            pad_idx = int(parts[3])
            self.midi_engine.trigger_pad(bank_idx, pad_idx, int(args[0]))
            return f"pad:{bank_idx}:{pad_idx}"

        if parts[1] == "tempo" and args and isinstance(self.link_source, SimulatedLinkSession):
            self.link_source.set_tempo(float(args[0]), time.monotonic())
            return f"tempo:{float(args[0]):.2f}"

        if parts[1] == "transport" and args and isinstance(self.link_source, SimulatedLinkSession):
            self.link_source.set_playing(bool(int(args[0])), time.monotonic())
            return f"playing:{bool(int(args[0]))}"

        return "unhandled"

    async def start(self) -> int:
        """Start UDP OSC listener; return bound port (useful when osc_port=0)."""
        loop = asyncio.get_running_loop()
        transport, _proto = await loop.create_datagram_endpoint(
            lambda: _OSCDatagramProtocol(self),
            local_addr=(self.osc_host, self.osc_port),
        )
        self._transport = transport
        sock = transport.get_extra_info("sockname")
        return int(sock[1]) if sock else self.osc_port

    async def run_clock_loop(self, *, duration_s: float | None = None) -> None:
        """Run monotonic phase-locked clock scheduling until stopped or duration expires."""
        start_t = time.monotonic()
        while not self._stop_event.is_set():
            now = time.monotonic()
            self.clock.step(now)
            if duration_s is not None and (now - start_t) >= duration_s:
                break
            delay = min(0.01, max(0.0005, self.clock.next_pulse_delay(now)))
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=delay)
            except asyncio.TimeoutError:
                continue

    def stop(self) -> None:
        self._stop_event.set()
        if self._transport is not None:
            self._transport.close()
            self._transport = None
