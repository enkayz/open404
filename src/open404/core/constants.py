"""Hardware, MIDI, binary-layout, and audio invariants for Open404-Live.

All identifiers follow clean-room public MIDI specifications and observed
project container dimensions. For use with Roland SP-404MKII and Ableton Live.
Not affiliated with or endorsed by Roland Corporation or Ableton AG.
"""

from __future__ import annotations

# Project & bank topology
NUM_PROJECTS: int = 16
BANK_NAMES: tuple[str, ...] = ("A", "B", "C", "D", "E", "F", "G", "H", "I", "J")
NUM_BANKS: int = len(BANK_NAMES)
PADS_PER_BANK: int = 16
TOTAL_PADS: int = NUM_BANKS * PADS_PER_BANK  # 160
TOTAL_PATTERNS: int = TOTAL_PADS  # 160

# PADCONF.BIN dimensions (little-endian)
PADCONF_SIZE_BYTES: int = 52_000  # 0xCB20
PADCONF_HEADER_BYTES: int = 160
PADCONF_RECORD_BYTES: int = 324
PADCONF_LEGACY_SIZE_BYTES: int = 31_488  # 128 + 160 * 196
PADCONF_LEGACY_HEADER_BYTES: int = 128
PADCONF_LEGACY_RECORD_BYTES: int = 196

BPM_HUNDREDTHS_MIN: int = 4_000  # 40.00 BPM
BPM_HUNDREDTHS_MAX: int = 20_000  # 200.00 BPM
BPM_HUNDREDTHS_DEFAULT: int = 12_000  # 120.00 BPM

# Sequencer timing invariants
PPQN: int = 480
TICKS_PER_BAR_4_4: int = PPQN * 4  # 1,920
MIN_PATTERN_BARS: int = 1
MAX_PATTERN_BARS: int = 64
MIN_PATTERN_TICKS: int = MIN_PATTERN_BARS * TICKS_PER_BAR_4_4  # 1,920
MAX_PATTERN_TICKS: int = MAX_PATTERN_BARS * TICKS_PER_BAR_4_4  # 122,880
MIDI_CLOCK_PPQN: int = 24

# Canonical audio target
CANONICAL_SAMPLE_RATE: int = 48_000
CANONICAL_BIT_DEPTH: int = 16
WAV_FORMAT_PCM: int = 1
WAV_FORMAT_IEEE_FLOAT: int = 3
WAV_FORMAT_EXTENSIBLE: int = 0xFFFE
MAX_MONO_VOICES: int = 32
MAX_STEREO_VOICES: int = 16
DEFAULT_MONO_THRESHOLD_DB: float = -60.0

# Boot screen OLED geometry
OLED_WIDTH: int = 128
OLED_HEIGHT: int = 64
OLED_BPP: int = 1

# USB identity
ROLAND_USB_VID: int = 0x0582
SP404MK2_USB_PID: int = 0x02E7

# MIDI channels (0-indexed wire channels)
MODE_A_BASE_NOTE: int = 36  # C2 in Mode A documentation / C1 in Ableton Drum Rack
MODE_B_DEFAULT_CH_OFFSET: int = 0
MODE_B_DEFAULT_NOTE_OFFSET: int = 36
CHROMATIC_WIRE_CHANNEL: int = 15  # User Ch 16
CHROMATIC_ROOT_NOTE: int = 60  # C4
VOCODER_WIRE_CHANNEL: int = 10  # User Ch 11

# 5-Channel FX Bus matrix (fixed wire channels 0..4 / User Ch 1..5)
BUS_NAMES: tuple[str, ...] = ("BUS 1", "BUS 2", "BUS 3", "BUS 4", "INPUT FX")
BUS_WIRE_CHANNELS: tuple[int, ...] = (0, 1, 2, 3, 4)
NUM_FX_BUSES: int = len(BUS_WIRE_CHANNELS)

FX_CC_CTRL1: int = 16
FX_CC_CTRL2: int = 17
FX_CC_CTRL3: int = 18
FX_CC_GRAB: int = 19
FX_CC_CTRL4: int = 80
FX_CC_CTRL5: int = 81
FX_CC_CTRL6: int = 82
FX_CC_SELECT: int = 83
FX_CTRL_CCS: tuple[int, ...] = (
    FX_CC_CTRL1,
    FX_CC_CTRL2,
    FX_CC_CTRL3,
    FX_CC_CTRL4,
    FX_CC_CTRL5,
    FX_CC_CTRL6,
)

# 37 MFX algorithms (plus 0 = Bypass/Off)
MFX_CATALOG: dict[int, str] = {
    0: "Bypass",
    1: "Filter+Drive",
    2: "Resonator",
    3: "Sync Delay",
    4: "TimeCtrlDly",
    5: "Cassette Sim",
    6: "Lo-fi",
    7: "303 VinylSim",
    8: "404 VinylSim",
    9: "Chorus",
    10: "JUNO Chorus",
    11: "Flanger",
    12: "Phaser",
    13: "Wah",
    14: "Slicer",
    15: "Tremolo/Pan",
    16: "Chromatic PS",
    17: "Hyper-Reso",
    18: "Ring Mod",
    19: "Crusher",
    20: "Overdrive",
    21: "Distortion",
    22: "Equalizer",
    23: "Compressor",
    24: "Reverb",
    25: "SX Reverb",
    26: "SX Delay",
    27: "Cloud Delay",
    28: "Tape Echo",
    29: "Super Filter",
    30: "WrmSaturator",
    31: "Scatter",
    32: "Downer",
    33: "Ha-Dou",
    34: "Ko-Da-Ma",
    35: "Zan-Zou",
    36: "To-Gu-Ro",
    37: "Stopper",
}

# 17 Input FX algorithms (plus 0 = Bypass/Off)
INPUT_FX_CATALOG: dict[int, str] = {
    0: "Bypass",
    1: "Auto Pitch",
    2: "Vocoder",
    3: "Harmony",
    4: "Gt Amp Sim",
    5: "Chorus",
    6: "JUNO Chorus",
    7: "Reverb",
    8: "TimeCtrlDly",
    9: "Chromatic PS",
    10: "Downer",
    11: "WrmSaturator",
    12: "303 VinylSim",
    13: "404 VinylSim",
    14: "Cassette Sim",
    15: "Lo-fi",
    16: "Equalizer",
    17: "Compressor",
}

# DJ Mode CCs
DJ_DECK1_WIRE_CHANNEL: int = 0
DJ_DECK2_WIRE_CHANNEL: int = 1
DJ_CC_VOLUME: int = 7
DJ_CC_CROSSFADER: int = 8  # Ch 1 (wire 0)
DJ_CC_BEND_PLUS: int = 24
DJ_CC_BEND_MINUS: int = 25
DJ_CC_BPM_PLUS: int = 26
DJ_CC_BPM_MINUS: int = 27

# Looper Mode CCs (Ch 1 / wire 0)
LOOPER_WIRE_CHANNEL: int = 0
LOOPER_CC_RESET_TEMPO: int = 86
LOOPER_CC_DELETE: int = 87
LOOPER_CC_RECORD: int = 88
LOOPER_CC_OVERDUB: int = 89
LOOPER_CC_PLAY_RATE: int = 90
LOOPER_CC_UNDO_REDO: int = 91  # 127 = Undo, 0 = Redo

# MIDI Real-Time status bytes
MIDI_TIMING_CLOCK: int = 0xF8
MIDI_START: int = 0xFA
MIDI_CONTINUE: int = 0xFB
MIDI_STOP: int = 0xFC

# Pattern binary markers
PTN_RECORD_BYTES: int = 8
PTN_FOOTER_BYTES: int = 16
PTN_FOOTER_MAGIC: bytes = b"\x00\x8c"
PTN_PAD_BASE_ID: int = 0x2F
PTN_NULL_ADVANCE_ID: int = 0x80
PTN_MOTION_CC_BASE_ID: int = 0xE0  # 0xE0..0xE4 => wire bus channel 0..4
PTN_DOOM_PLOCK_ID: int = 0xF0

# Mute group range
MAX_MUTE_GROUPS: int = 10


def pad_slot_index(bank_idx: int, pad_idx: int) -> int:
    """Return 0-based global slot index (0..159) for bank/pad indices."""
    if not (0 <= bank_idx < NUM_BANKS):
        raise ValueError(f"bank_idx must be in 0..{NUM_BANKS - 1}, got {bank_idx}")
    if not (0 <= pad_idx < PADS_PER_BANK):
        raise ValueError(f"pad_idx must be in 0..{PADS_PER_BANK - 1}, got {pad_idx}")
    return bank_idx * PADS_PER_BANK + pad_idx


def split_slot_index(slot_idx: int) -> tuple[int, int]:
    """Return (bank_idx, pad_idx) for a 0-based global slot index (0..159)."""
    if not (0 <= slot_idx < TOTAL_PADS):
        raise ValueError(f"slot_idx must be in 0..{TOTAL_PADS - 1}, got {slot_idx}")
    return divmod(slot_idx, PADS_PER_BANK)


def pad_label(slot_idx: int) -> str:
    """Return human-readable pad label such as 'A01' .. 'J16'."""
    bank_idx, pad_idx = split_slot_index(slot_idx)
    return f"{BANK_NAMES[bank_idx]}{pad_idx + 1:02d}"


def parse_pad_label(label: str) -> int:
    """Parse labels such as 'A1', 'A01', or 'j16' into global slot index 0..159."""
    cleaned = label.strip().upper()
    if len(cleaned) < 2:
        raise ValueError(f"Invalid pad label: {label!r}")
    bank_char = cleaned[0]
    if bank_char not in BANK_NAMES:
        raise ValueError(f"Unknown bank {bank_char!r} in label {label!r}")
    try:
        pad_num = int(cleaned[1:])
    except ValueError as exc:
        raise ValueError(f"Invalid pad number in label {label!r}") from exc
    if not (1 <= pad_num <= PADS_PER_BANK):
        raise ValueError(f"Pad number must be 1..{PADS_PER_BANK}, got {pad_num}")
    return pad_slot_index(BANK_NAMES.index(bank_char), pad_num - 1)


def sample_filename(slot_idx: int) -> str:
    """Return 1-indexed SP-404MKII sample filename ('SMPL0001.SMP'..'SMPL0160.SMP')."""
    if not (0 <= slot_idx < TOTAL_PADS):
        raise ValueError(f"slot_idx must be in 0..{TOTAL_PADS - 1}, got {slot_idx}")
    return f"SMPL{slot_idx + 1:04d}.SMP"


def pattern_filename(slot_idx: int) -> str:
    """Return 1-indexed SP-404MKII pattern filename ('PTN00001.BIN'..'PTN00160.BIN')."""
    if not (0 <= slot_idx < TOTAL_PATTERNS):
        raise ValueError(f"slot_idx must be in 0..{TOTAL_PATTERNS - 1}, got {slot_idx}")
    return f"PTN{slot_idx + 1:05d}.BIN"


def project_dirname(project_num: int) -> str:
    """Return canonical project directory name ('PROJECT_01'..'PROJECT_16')."""
    if not (1 <= project_num <= NUM_PROJECTS):
        raise ValueError(f"project_num must be in 1..{NUM_PROJECTS}, got {project_num}")
    return f"PROJECT_{project_num:02d}"


def pad_to_mode_a(bank_idx: int, pad_idx: int) -> tuple[int, int]:
    """Map (bank_idx, pad_idx) to Mode A (wire_channel, note)."""
    pad_slot_index(bank_idx, pad_idx)
    wire_channel = 0 if bank_idx < 5 else 1
    note = MODE_A_BASE_NOTE + ((bank_idx % 5) * PADS_PER_BANK) + pad_idx
    return wire_channel, note


def mode_a_to_pad(wire_channel: int, note: int) -> tuple[int, int] | None:
    """Map Mode A (wire_channel, note) back to (bank_idx, pad_idx), or None."""
    if wire_channel not in (0, 1):
        return None
    if not (36 <= note <= 115):
        return None
    offset = note - MODE_A_BASE_NOTE
    bank_in_half, pad_idx = divmod(offset, PADS_PER_BANK)
    bank_idx = bank_in_half + (5 if wire_channel == 1 else 0)
    return bank_idx, pad_idx


def pad_to_mode_b(
    bank_idx: int,
    pad_idx: int,
    *,
    ch_offset: int = MODE_B_DEFAULT_CH_OFFSET,
    note_offset: int = MODE_B_DEFAULT_NOTE_OFFSET,
) -> tuple[int, int]:
    """Map (bank_idx, pad_idx) to Mode B (wire_channel, note)."""
    pad_slot_index(bank_idx, pad_idx)
    wire_channel = (ch_offset + bank_idx) % 16
    note = note_offset + pad_idx
    if not (0 <= note <= 127):
        raise ValueError(f"Mode B note out of range 0..127: {note}")
    return wire_channel, note


def mode_b_to_pad(
    wire_channel: int,
    note: int,
    *,
    ch_offset: int = MODE_B_DEFAULT_CH_OFFSET,
    note_offset: int = MODE_B_DEFAULT_NOTE_OFFSET,
) -> tuple[int, int] | None:
    """Map Mode B (wire_channel, note) back to (bank_idx, pad_idx), or None."""
    bank_idx = (wire_channel - ch_offset) % 16
    if not (0 <= bank_idx < NUM_BANKS):
        return None
    pad_idx = note - note_offset
    if not (0 <= pad_idx < PADS_PER_BANK):
        return None
    return bank_idx, pad_idx


def effect_name_for_bus(wire_channel: int, effect_id: int) -> str:
    """Return human-readable FX name for a bus wire channel (0..4) and CC 83 value."""
    catalog = INPUT_FX_CATALOG if wire_channel == 4 else MFX_CATALOG
    return catalog.get(effect_id, f"FX_{effect_id}")


# Precomputed lookup tables for default Mode A and Mode B
MODE_A_PAD_TO_MIDI: dict[int, tuple[int, int]] = {
    slot: pad_to_mode_a(*split_slot_index(slot)) for slot in range(TOTAL_PADS)
}
MODE_A_MIDI_TO_PAD: dict[tuple[int, int], int] = {
    addr: slot for slot, addr in MODE_A_PAD_TO_MIDI.items()
}
MODE_B_PAD_TO_MIDI: dict[int, tuple[int, int]] = {
    slot: pad_to_mode_b(*split_slot_index(slot)) for slot in range(TOTAL_PADS)
}
MODE_B_MIDI_TO_PAD: dict[tuple[int, int], int] = {
    addr: slot for slot, addr in MODE_B_PAD_TO_MIDI.items()
}
