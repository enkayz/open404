"""Core domain dataclasses for SP-404MKII projects, pads, patterns, and FX buses."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum, StrEnum

from open404.core.constants import (
    BPM_HUNDREDTHS_DEFAULT,
    BPM_HUNDREDTHS_MAX,
    BPM_HUNDREDTHS_MIN,
    CANONICAL_SAMPLE_RATE,
    FX_CC_CTRL1,
    FX_CC_CTRL2,
    FX_CC_CTRL3,
    FX_CC_CTRL4,
    FX_CC_CTRL5,
    FX_CC_CTRL6,
    FX_CC_SELECT,
    MAX_MUTE_GROUPS,
    MAX_PATTERN_BARS,
    MIN_PATTERN_BARS,
    NUM_BANKS,
    NUM_FX_BUSES,
    NUM_PROJECTS,
    PPQN,
    TICKS_PER_BAR_4_4,
    TOTAL_PADS,
    effect_name_for_bus,
    pad_label,
    pattern_filename,
    project_dirname,
    sample_filename,
    split_slot_index,
)


class MidiMode(StrEnum):
    """Hardware MIDI channel/note addressing schemes."""

    MODE_A = "mode_a"
    MODE_B = "mode_b"


class BusRoute(IntEnum):
    """Per-pad FX bus routing assignment."""

    DRY = 0
    BUS_1 = 1
    BUS_2 = 2


class LoopMode(IntEnum):
    """Pad loop playback mode."""

    OFF = 0
    FORWARD = 1
    PING_PONG = 2


@dataclass(slots=True)
class PadEnvelope:
    """Volume envelope parameters stored per pad (0..127 MIDI-scaled)."""

    attack: int = 0
    hold: int = 127
    release: int = 0

    def __post_init__(self) -> None:
        for name in ("attack", "hold", "release"):
            val = getattr(self, name)
            if not (0 <= val <= 127):
                raise ValueError(f"{name} must be in 0..127, got {val}")


@dataclass(slots=True)
class PadSlot:
    """Configuration and optional PCM payload for one of the 160 SP-404MKII pads."""

    slot_index: int
    name: str = ""
    populated: bool = False
    sample_rate: int = CANONICAL_SAMPLE_RATE
    channels: int = 2
    bpm_hundredths: int = BPM_HUNDREDTHS_DEFAULT
    start_frame: int = 0
    end_frame: int = 0
    loop_frame: int = 0
    volume: int = 100
    pan: int = 64  # 0=L, 64=C, 127=R
    pitch_semitones: int = 0  # -12..+12 typical, stored as i8
    fine_cents: int = 0  # -50..+50 typical, stored as i8
    gate: bool = False
    loop_mode: LoopMode = LoopMode.OFF
    reverse: bool = False
    bpm_sync: bool = False
    vinyl_mode: bool = True
    mute_group: int = 0  # 0=Off, 1..10
    bus_route: BusRoute = BusRoute.DRY
    envelope: PadEnvelope = field(default_factory=PadEnvelope)
    raw_pcm: bytes | None = None
    header_remnant: bytes | None = None

    def __post_init__(self) -> None:
        if not (0 <= self.slot_index < TOTAL_PADS):
            raise ValueError(f"slot_index must be in 0..{TOTAL_PADS - 1}, got {self.slot_index}")
        if self.channels not in (1, 2):
            raise ValueError(f"channels must be 1 or 2, got {self.channels}")
        if not (0 <= self.bpm_hundredths <= 65535):
            raise ValueError(f"bpm_hundredths out of uint16 range: {self.bpm_hundredths}")
        if not (0 <= self.volume <= 127):
            raise ValueError(f"volume must be in 0..127, got {self.volume}")
        if not (0 <= self.pan <= 127):
            raise ValueError(f"pan must be in 0..127, got {self.pan}")
        if not (-128 <= self.pitch_semitones <= 127):
            raise ValueError(f"pitch_semitones must fit int8, got {self.pitch_semitones}")
        if not (-128 <= self.fine_cents <= 127):
            raise ValueError(f"fine_cents must fit int8, got {self.fine_cents}")
        if not (0 <= self.mute_group <= MAX_MUTE_GROUPS):
            raise ValueError(f"mute_group must be in 0..{MAX_MUTE_GROUPS}, got {self.mute_group}")
        if self.start_frame < 0 or self.end_frame < 0 or self.loop_frame < 0:
            raise ValueError("Frame indices must be non-negative")

    @property
    def bank_index(self) -> int:
        return split_slot_index(self.slot_index)[0]

    @property
    def pad_index(self) -> int:
        return split_slot_index(self.slot_index)[1]

    @property
    def label(self) -> str:
        return pad_label(self.slot_index)

    @property
    def smp_filename(self) -> str:
        return sample_filename(self.slot_index)

    @property
    def bpm(self) -> float:
        return self.bpm_hundredths / 100.0

    @bpm.setter
    def bpm(self, value: float) -> None:
        hundredths = int(round(value * 100.0))
        if not (BPM_HUNDREDTHS_MIN <= hundredths <= BPM_HUNDREDTHS_MAX):
            raise ValueError(
                f"BPM must be in {BPM_HUNDREDTHS_MIN / 100:.2f}..{BPM_HUNDREDTHS_MAX / 100:.2f}, "
                f"got {value}"
            )
        self.bpm_hundredths = hundredths

    @property
    def loop_enabled(self) -> bool:
        return self.loop_mode != LoopMode.OFF


@dataclass(slots=True)
class PatternEvent:
    """Single 480-PPQN event inside a pattern: pad trigger or FX bus motion CC."""

    tick: int
    slot_index: int | None = None
    velocity: int = 100
    duration_ticks: int = 120
    micro_offset: int = 0
    bus_channel: int | None = None  # 0..4 for FX Bus motion CC
    cc_number: int | None = None
    cc_value: int | None = None
    plocks: dict[int, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.tick < 0:
            raise ValueError(f"tick must be non-negative, got {self.tick}")
        is_note = self.slot_index is not None
        is_cc = self.bus_channel is not None
        if is_note == is_cc:
            raise ValueError("PatternEvent must specify exactly one of slot_index or bus_channel")
        if is_note:
            assert self.slot_index is not None
            if not (0 <= self.slot_index < TOTAL_PADS):
                raise ValueError(f"slot_index must be in 0..{TOTAL_PADS - 1}, got {self.slot_index}")
            if not (1 <= self.velocity <= 127):
                raise ValueError(f"note velocity must be in 1..127, got {self.velocity}")
            if self.duration_ticks < 1:
                raise ValueError(f"duration_ticks must be >= 1, got {self.duration_ticks}")
            if not (-128 <= self.micro_offset <= 127):
                raise ValueError(f"micro_offset must fit int8, got {self.micro_offset}")
        else:
            assert self.bus_channel is not None
            if not (0 <= self.bus_channel < NUM_FX_BUSES):
                raise ValueError(f"bus_channel must be in 0..{NUM_FX_BUSES - 1}, got {self.bus_channel}")
            if self.cc_number is None or not (0 <= self.cc_number <= 127):
                raise ValueError(f"cc_number must be in 0..127, got {self.cc_number}")
            if self.cc_value is None or not (0 <= self.cc_value <= 127):
                raise ValueError(f"cc_value must be in 0..127, got {self.cc_value}")

    @property
    def is_note_event(self) -> bool:
        return self.slot_index is not None

    @property
    def is_motion_cc(self) -> bool:
        return self.bus_channel is not None

    @property
    def beat(self) -> float:
        return self.tick / float(PPQN)

    @property
    def duration_beats(self) -> float:
        return self.duration_ticks / float(PPQN)


@dataclass(slots=True)
class PatternSlot:
    """One of the 160 SP-404MKII sequencer pattern slots (1..64 bars at 480 PPQN)."""

    slot_index: int
    bars: int = 2
    bpm_hundredths: int = BPM_HUNDREDTHS_DEFAULT
    loop_start_tick: int = 0
    loop_end_tick: int = 0
    time_sig_num: int = 4
    time_sig_den: int = 4
    events: list[PatternEvent] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not (0 <= self.slot_index < TOTAL_PADS):
            raise ValueError(f"slot_index must be in 0..{TOTAL_PADS - 1}, got {self.slot_index}")
        if not (MIN_PATTERN_BARS <= self.bars <= MAX_PATTERN_BARS):
            raise ValueError(
                f"bars must be in {MIN_PATTERN_BARS}..{MAX_PATTERN_BARS}, got {self.bars}"
            )
        if self.loop_end_tick == 0:
            self.loop_end_tick = self.bars * TICKS_PER_BAR_4_4

    @property
    def label(self) -> str:
        return pad_label(self.slot_index)

    @property
    def ptn_filename(self) -> str:
        return pattern_filename(self.slot_index)

    @property
    def total_ticks(self) -> int:
        return self.bars * TICKS_PER_BAR_4_4

    @property
    def bpm(self) -> float:
        return self.bpm_hundredths / 100.0


@dataclass(slots=True)
class BusFXState:
    """Live or recalled state for one of the 5 FX buses (wire channels 0..4)."""

    wire_channel: int
    effect_id: int = 0
    ctrl1: int = 64
    ctrl2: int = 64
    ctrl3: int = 64
    ctrl4: int = 64
    ctrl5: int = 64
    ctrl6: int = 64
    grab_active: bool = False

    def __post_init__(self) -> None:
        if not (0 <= self.wire_channel < NUM_FX_BUSES):
            raise ValueError(f"wire_channel must be in 0..{NUM_FX_BUSES - 1}, got {self.wire_channel}")
        max_fx = 17 if self.wire_channel == 4 else 37
        if not (0 <= self.effect_id <= max_fx):
            raise ValueError(f"effect_id for ch {self.wire_channel} must be 0..{max_fx}, got {self.effect_id}")
        for idx in range(1, 7):
            val = getattr(self, f"ctrl{idx}")
            if not (0 <= val <= 127):
                raise ValueError(f"ctrl{idx} must be in 0..127, got {val}")

    @property
    def effect_name(self) -> str:
        return effect_name_for_bus(self.wire_channel, self.effect_id)

    def as_cc_map(self) -> dict[int, int]:
        """Return CC number -> value mapping matching the hardware FX matrix."""
        return {
            FX_CC_SELECT: self.effect_id,
            FX_CC_CTRL1: self.ctrl1,
            FX_CC_CTRL2: self.ctrl2,
            FX_CC_CTRL3: self.ctrl3,
            FX_CC_CTRL4: self.ctrl4,
            FX_CC_CTRL5: self.ctrl5,
            FX_CC_CTRL6: self.ctrl6,
        }

    def apply_cc(self, cc_number: int, value: int) -> bool:
        """Apply an FX bus CC message; return True if handled."""
        clamped = max(0, min(127, value))
        if cc_number == FX_CC_SELECT:
            max_fx = 17 if self.wire_channel == 4 else 37
            self.effect_id = min(max_fx, clamped)
            return True
        cc_to_attr = {
            FX_CC_CTRL1: "ctrl1",
            FX_CC_CTRL2: "ctrl2",
            FX_CC_CTRL3: "ctrl3",
            FX_CC_CTRL4: "ctrl4",
            FX_CC_CTRL5: "ctrl5",
            FX_CC_CTRL6: "ctrl6",
        }
        attr = cc_to_attr.get(cc_number)
        if attr is not None:
            setattr(self, attr, clamped)
            return True
        return False

    def snapshot(self) -> BusFXState:
        """Return a detached copy for EFX Grab caching."""
        return BusFXState(
            wire_channel=self.wire_channel,
            effect_id=self.effect_id,
            ctrl1=self.ctrl1,
            ctrl2=self.ctrl2,
            ctrl3=self.ctrl3,
            ctrl4=self.ctrl4,
            ctrl5=self.ctrl5,
            ctrl6=self.ctrl6,
            grab_active=self.grab_active,
        )


@dataclass(slots=True)
class SPProject:
    """In-memory representation of an SP-404MKII PROJECT_nn directory."""

    project_number: int = 1
    name: str = "OPEN404"
    bpm_hundredths: int = BPM_HUNDREDTHS_DEFAULT
    bank_bpms: list[int] = field(default_factory=lambda: [BPM_HUNDREDTHS_DEFAULT] * NUM_BANKS)
    pads: list[PadSlot] = field(default_factory=lambda: [PadSlot(slot_index=i) for i in range(TOTAL_PADS)])
    patterns: dict[int, PatternSlot] = field(default_factory=dict)
    bus_states: dict[int, BusFXState] = field(
        default_factory=lambda: {ch: BusFXState(wire_channel=ch) for ch in range(NUM_FX_BUSES)}
    )
    raw_padconf: bytes | None = None

    def __post_init__(self) -> None:
        if not (1 <= self.project_number <= NUM_PROJECTS):
            raise ValueError(f"project_number must be in 1..{NUM_PROJECTS}, got {self.project_number}")
        if len(self.pads) != TOTAL_PADS:
            raise ValueError(f"pads must have length {TOTAL_PADS}, got {len(self.pads)}")
        if len(self.bank_bpms) != NUM_BANKS:
            raise ValueError(f"bank_bpms must have length {NUM_BANKS}, got {len(self.bank_bpms)}")

    @property
    def dirname(self) -> str:
        return project_dirname(self.project_number)

    @property
    def bpm(self) -> float:
        return self.bpm_hundredths / 100.0

    @bpm.setter
    def bpm(self, value: float) -> None:
        hundredths = int(round(value * 100.0))
        if not (BPM_HUNDREDTHS_MIN <= hundredths <= BPM_HUNDREDTHS_MAX):
            raise ValueError(f"BPM out of range: {value}")
        self.bpm_hundredths = hundredths

    @property
    def populated_pads(self) -> list[PadSlot]:
        return [pad for pad in self.pads if pad.populated]

    @property
    def populated_banks(self) -> list[str]:
        from open404.core.constants import BANK_NAMES

        seen = sorted({pad.bank_index for pad in self.pads if pad.populated})
        return [BANK_NAMES[i] for i in seen]

    @classmethod
    def create_empty(cls, project_number: int = 1, name: str = "OPEN404", bpm: float = 120.0) -> SPProject:
        hundredths = int(round(bpm * 100.0))
        if not (BPM_HUNDREDTHS_MIN <= hundredths <= BPM_HUNDREDTHS_MAX):
            raise ValueError(f"BPM out of range: {bpm}")
        pads = [PadSlot(slot_index=i, bpm_hundredths=hundredths) for i in range(TOTAL_PADS)]
        return cls(
            project_number=project_number,
            name=name[:16],
            bpm_hundredths=hundredths,
            bank_bpms=[hundredths] * NUM_BANKS,
            pads=pads,
        )
