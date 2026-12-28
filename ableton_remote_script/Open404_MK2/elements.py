"""Hardware element definitions for Open404_MK2 (16 pads, Sub Pad, CTRL 1-6, DJ/Looper)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

MIDI_NOTE_TYPE = 0
MIDI_CC_TYPE = 1

try:
    from ableton.v3.control_surface import ElementsBase as _ElementsBase  # type: ignore[import-not-found]
    from ableton.v3.control_surface import MapMode  # type: ignore[import-not-found]
    from ableton.v3.control_surface.elements import ButtonMatrixElement  # type: ignore[import-not-found]
except ImportError:
    class MapMode:  # type: ignore[no-redef]
        Absolute = "absolute"

    @dataclass
    class ControlElementStub:
        """Minimal MIDI element compatible with Live's Button/Encoder APIs."""

        name: str
        msg_type: int
        channel: int
        identifier: int
        is_momentary: bool = True
        map_mode: str = MapMode.Absolute
        sent_values: list[int] = field(default_factory=list)
        listeners: list[Callable[[int], None]] = field(default_factory=list)
        suppress_forwarding: bool = False
        _enabled: bool = True

        def send_value(self, value: int, force: bool = False) -> None:
            if force or self._enabled:
                self.sent_values.append(int(value) & 0x7F)

        def add_value_listener(self, callback: Callable[[int], None]) -> None:
            if callback not in self.listeners:
                self.listeners.append(callback)

        def receive_value(self, value: int) -> None:
            for cb in list(self.listeners):
                cb(int(value) & 0x7F)

        def set_channel(self, channel: int) -> None:
            self.channel = channel & 0x0F

        def set_identifier(self, identifier: int) -> None:
            self.identifier = identifier & 0x7F

        def set_enabled(self, enabled: bool) -> None:
            self._enabled = bool(enabled)

    class ButtonMatrixElement:  # type: ignore[no-redef]
        """4x4 grid wrapper holding rows of ControlElementStub buttons."""

        def __init__(self, rows: list[list[ControlElementStub]], name: str = "") -> None:
            self.rows = rows
            self.name = name

        @property
        def buttons(self) -> list[ControlElementStub]:
            return [btn for row in self.rows for btn in row]

        def get_button(self, col: int, row: int) -> ControlElementStub:
            return self.rows[row][col]

    class _ElementsBase:  # type: ignore[no-redef]
        """Clean-room ElementsBase supporting add_button/add_encoder/add_button_matrix."""

        def __init__(self, *args: object, **kwargs: object) -> None:
            self._registry: dict[str, object] = {}

        def add_button(
            self,
            identifier: int,
            name: str,
            *,
            channel: int = 0,
            msg_type: int = MIDI_CC_TYPE,
            is_momentary: bool = True,
        ) -> ControlElementStub:
            el = ControlElementStub(
                name=name,
                msg_type=msg_type,
                channel=channel,
                identifier=identifier,
                is_momentary=is_momentary,
            )
            self._registry[name] = el
            setattr(self, name, el)
            return el

        def add_encoder(
            self,
            identifier: int,
            name: str,
            *,
            channel: int = 0,
            map_mode: str = MapMode.Absolute,
        ) -> ControlElementStub:
            el = ControlElementStub(
                name=name,
                msg_type=MIDI_CC_TYPE,
                channel=channel,
                identifier=identifier,
                is_momentary=False,
                map_mode=map_mode,
            )
            self._registry[name] = el
            setattr(self, name, el)
            return el

        def add_matrix(
            self,
            identifiers: list[list[int]],
            base_name: str,
            *,
            channels: int = 0,
            msg_type: int = MIDI_NOTE_TYPE,
        ) -> ButtonMatrixElement:
            rows: list[list[ControlElementStub]] = []
            for r_idx, row_ids in enumerate(identifiers):
                row_els: list[ControlElementStub] = []
                for c_idx, ident in enumerate(row_ids):
                    el = ControlElementStub(
                        name=f"{base_name}_{r_idx}_{c_idx}",
                        msg_type=msg_type,
                        channel=channels,
                        identifier=ident,
                    )
                    row_els.append(el)
                rows.append(row_els)
            matrix = ButtonMatrixElement(rows=rows, name=base_name)
            self._registry[base_name] = matrix
            setattr(self, base_name, matrix)
            return matrix


class Elements(_ElementsBase):
    """Maps physical SP-404MKII controls into Live Control Surface elements."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        # 4x4 physical pad grid (Bank A default notes 36..51, Ch 1 / wire 0)
        pad_rows = [
            [36 + row * 4 + col for col in range(4)]
            for row in range(4)
        ]
        if hasattr(self, "add_matrix"):
            self.pads = self.add_matrix(
                pad_rows,
                "pads",
                channels=0,
                msg_type=MIDI_NOTE_TYPE,
            )
        else:
            self.add_button_matrix(
                pad_rows,
                "pads",
                channels=0,
                msg_type=MIDI_NOTE_TYPE,
            )

        # SUB PAD modifier (CC 116 momentary on wire Ch 0)
        self.add_button(116, "sub_pad", channel=0, msg_type=MIDI_CC_TYPE, is_momentary=True)

        # Page 1 & Page 2 FX / Macro knobs (Bus 1 default wire Ch 0)
        self.add_encoder(16, "ctrl_1", channel=0, map_mode=MapMode.Absolute)
        self.add_encoder(17, "ctrl_2", channel=0, map_mode=MapMode.Absolute)
        self.add_encoder(18, "ctrl_3", channel=0, map_mode=MapMode.Absolute)
        self.add_encoder(80, "ctrl_4", channel=0, map_mode=MapMode.Absolute)
        self.add_encoder(81, "ctrl_5", channel=0, map_mode=MapMode.Absolute)
        self.add_encoder(82, "ctrl_6", channel=0, map_mode=MapMode.Absolute)
        self.add_encoder(83, "fx_select", channel=0, map_mode=MapMode.Absolute)

        # DJ Mode controls
        self.add_encoder(7, "dj_deck1_vol", channel=0, map_mode=MapMode.Absolute)
        self.add_encoder(7, "dj_deck2_vol", channel=1, map_mode=MapMode.Absolute)
        self.add_encoder(8, "dj_crossfader", channel=0, map_mode=MapMode.Absolute)
        self.add_button(24, "dj_bend_plus", channel=0, msg_type=MIDI_CC_TYPE)
        self.add_button(25, "dj_bend_minus", channel=0, msg_type=MIDI_CC_TYPE)
        self.add_button(26, "dj_bpm_plus", channel=0, msg_type=MIDI_CC_TYPE)
        self.add_button(27, "dj_bpm_minus", channel=0, msg_type=MIDI_CC_TYPE)

        # Looper Mode controls (wire Ch 0)
        self.add_button(86, "looper_reset_tempo", channel=0, msg_type=MIDI_CC_TYPE)
        self.add_button(87, "looper_delete", channel=0, msg_type=MIDI_CC_TYPE)
        self.add_button(88, "looper_record", channel=0, msg_type=MIDI_CC_TYPE)
        self.add_button(89, "looper_overdub", channel=0, msg_type=MIDI_CC_TYPE)
        self.add_encoder(90, "looper_play_rate", channel=0, map_mode=MapMode.Absolute)
        self.add_button(91, "looper_undo_redo", channel=0, msg_type=MIDI_CC_TYPE)

    def rebind_pad_bank(self, bank_idx: int, *, mode: str = "mode_b") -> tuple[int, int]:
        """Re-address the 4x4 pad matrix to Bank A-J for Mode A or Mode B."""
        if not (0 <= bank_idx <= 9):
            raise ValueError(f"bank_idx must be 0..9, got {bank_idx}")
        if mode == "mode_a":
            wire_ch = 0 if bank_idx < 5 else 1
            base_note = 36 + (bank_idx % 5) * 16
        else:
            wire_ch = bank_idx
            base_note = 36
        pad_matrix = getattr(self, "pads", None)
        if pad_matrix is not None and hasattr(pad_matrix, "rows"):
            for r_idx, row in enumerate(pad_matrix.rows):
                for c_idx, btn in enumerate(row):
                    if hasattr(btn, "set_channel"):
                        btn.set_channel(wire_ch)
                    if hasattr(btn, "set_identifier"):
                        btn.set_identifier(base_note + r_idx * 4 + c_idx)
        return wire_ch, base_note
