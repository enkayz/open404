"""Mode 1 (4x4 Session Ring) and Mode 2 (Zero-Double-Trigger Drum/Chromatic)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .skin import skin

BANK_NAMES: tuple[str, ...] = ("A", "B", "C", "D", "E", "F", "G", "H", "I", "J")


@dataclass
class SessionStateSnapshot:
    """Observable Session Ring state for status messages and unit tests."""

    track_offset: int = 0
    scene_offset: int = 0
    width: int = 4
    height: int = 4
    active_bank_idx: int = 0
    launched_clips: list[tuple[int, int]] = field(default_factory=list)
    launched_scenes: list[int] = field(default_factory=list)
    stopped_tracks: list[int] = field(default_factory=list)


class Open404SessionRingComponent:
    """Mode 1: 4-Track x 4-Scene Session Ring with SUB PAD layer actions.

    Pad numbering is 1-based physical SP-404MKII pad index (1..16):
      - Default layer: Pads 1..16 fire clip slots in the 4x4 Session Ring.
      - SUB PAD held + Pads 5..8:   Stop clips on ring Tracks 1..4.
      - SUB PAD held + Pads 9..12:  Launch Scenes 1..4 inside ring.
      - SUB PAD held + Pads 13..16: Shift ring Left / Right / Up / Down.
    """

    def __init__(self, surface: Any, *, width: int = 4, height: int = 4) -> None:
        self.surface = surface
        self.state = SessionStateSnapshot(width=width, height=height)
        self.sub_pad_held: bool = False
        self.enabled: bool = True

    def _emit_message(self, text: str) -> None:
        if hasattr(self.surface, "show_message"):
            self.surface.show_message(text)

    def _song_tracks(self) -> list[Any]:
        song = getattr(self.surface, "song", None)
        if callable(song):
            song = song()
        return list(getattr(song, "visible_tracks", [])) if song is not None else []

    def _song_scenes(self) -> list[Any]:
        song = getattr(self.surface, "song", None)
        if callable(song):
            song = song()
        return list(getattr(song, "scenes", [])) if song is not None else []

    def set_sub_pad_held(self, held: bool) -> None:
        self.sub_pad_held = bool(held)

    def move_ring(self, *, dx: int = 0, dy: int = 0) -> None:
        tracks = self._song_tracks()
        scenes = self._song_scenes()
        max_x = max(0, len(tracks) - self.state.width) if tracks else 32
        max_y = max(0, len(scenes) - self.state.height) if scenes else 156
        self.state.track_offset = max(0, min(max_x, self.state.track_offset + dx))
        self.state.scene_offset = max(0, min(max_y, self.state.scene_offset + dy))
        bank_idx = min(len(BANK_NAMES) - 1, self.state.scene_offset // 4)
        self.state.active_bank_idx = bank_idx
        self._emit_message(
            f"Session Ring: Bank {BANK_NAMES[bank_idx]} | "
            f"Tracks {self.state.track_offset + 1}-{self.state.track_offset + self.state.width} | "
            f"Scenes {self.state.scene_offset + 1}-{self.state.scene_offset + self.state.height}"
        )
        if hasattr(self.surface, "set_session_highlight"):
            self.surface.set_session_highlight(
                self.state.track_offset,
                self.state.scene_offset,
                self.state.width,
                self.state.height,
                False,
            )

    def launch_clip(self, col: int, row: int) -> None:
        track_idx = self.state.track_offset + col
        scene_idx = self.state.scene_offset + row
        self.state.launched_clips.append((track_idx, scene_idx))
        tracks = self._song_tracks()
        if 0 <= track_idx < len(tracks):
            slots = getattr(tracks[track_idx], "clip_slots", [])
            if 0 <= scene_idx < len(slots) and hasattr(slots[scene_idx], "fire"):
                slots[scene_idx].fire()
        self.update_led(col, row, skin["Session.ClipTriggeredPlay"].midi_value)
        self._emit_message(f"Launch Clip T{track_idx + 1}:S{scene_idx + 1}")

    def stop_track_clips(self, col: int) -> None:
        track_idx = self.state.track_offset + col
        self.state.stopped_tracks.append(track_idx)
        tracks = self._song_tracks()
        if 0 <= track_idx < len(tracks) and hasattr(tracks[track_idx], "stop_all_clips"):
            tracks[track_idx].stop_all_clips()
        self._emit_message(f"Stop Track {track_idx + 1}")

    def launch_scene(self, row: int) -> None:
        scene_idx = self.state.scene_offset + row
        self.state.launched_scenes.append(scene_idx)
        scenes = self._song_scenes()
        if 0 <= scene_idx < len(scenes) and hasattr(scenes[scene_idx], "fire"):
            scenes[scene_idx].fire()
        self._emit_message(f"Launch Scene {scene_idx + 1}")

    def handle_pad_press(self, pad_number: int) -> str:
        """Handle physical pad press (1..16). Returns semantic action descriptor."""
        if not self.enabled:
            return "ignored"
        if not (1 <= pad_number <= 16):
            raise ValueError(f"pad_number must be 1..16, got {pad_number}")

        if self.sub_pad_held:
            if pad_number in (5, 6, 7, 8):
                col = pad_number - 5
                self.stop_track_clips(col)
                return f"stop_track:{self.state.track_offset + col}"
            if pad_number in (9, 10, 11, 12):
                row = pad_number - 9
                self.launch_scene(row)
                return f"launch_scene:{self.state.scene_offset + row}"
            if pad_number == 13:
                self.move_ring(dx=-1)
                return "ring_left"
            if pad_number == 14:
                self.move_ring(dx=1)
                return "ring_right"
            if pad_number == 15:
                self.move_ring(dy=-1)
                return "ring_up"
            if pad_number == 16:
                self.move_ring(dy=1)
                return "ring_down"
            return f"mode_switch:{pad_number}"

        row, col = divmod(pad_number - 1, 4)
        self.launch_clip(col, row)
        return f"launch_clip:{self.state.track_offset + col}:{self.state.scene_offset + row}"

    def update_led(self, col: int, row: int, midi_value: int) -> None:
        elements = getattr(self.surface, "elements", None)
        pad_matrix = getattr(elements, "pads", None)
        if pad_matrix is not None and hasattr(pad_matrix, "get_button"):
            btn = pad_matrix.get_button(col, row)
            btn.send_value(midi_value, force=True)

    def refresh_leds(self) -> None:
        tracks = self._song_tracks()
        for row in range(self.state.height):
            for col in range(self.state.width):
                t_idx = self.state.track_offset + col
                s_idx = self.state.scene_offset + row
                color = skin["Session.NoScene"].midi_value
                if 0 <= t_idx < len(tracks):
                    slots = getattr(tracks[t_idx], "clip_slots", [])
                    if 0 <= s_idx < len(slots):
                        slot = slots[s_idx]
                        if getattr(slot, "has_clip", False):
                            if getattr(slot, "is_playing", False):
                                color = skin["Session.ClipPlaying"].midi_value
                            elif getattr(slot, "is_recording", False):
                                color = skin["Session.ClipRecording"].midi_value
                            else:
                                color = skin["Session.ClipStopped"].midi_value
                self.update_led(col, row, color)


class InstrumentPassthroughComponent:
    """Mode 2: Transparent pad forwarding to armed Drum Rack / Simpler tracks."""

    def __init__(self, surface: Any) -> None:
        self.surface = surface
        self.enabled: bool = False
        self.active_feedback_channels: list[int] = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 15]

    def activate(self) -> None:
        self.enabled = True
        if hasattr(self.surface, "set_feedback_channels"):
            self.surface.set_feedback_channels(self.active_feedback_channels)
        elements = getattr(self.surface, "elements", None)
        pad_matrix = getattr(elements, "pads", None)
        if pad_matrix is not None and hasattr(pad_matrix, "buttons"):
            for btn in pad_matrix.buttons:
                btn.suppress_forwarding = False
                btn.set_enabled(False)
        if hasattr(self.surface, "show_message"):
            self.surface.show_message("Mode: DRUM_AND_CHROMATIC (Direct Passthrough)")

    def deactivate(self) -> None:
        self.enabled = False
        elements = getattr(self.surface, "elements", None)
        pad_matrix = getattr(elements, "pads", None)
        if pad_matrix is not None and hasattr(pad_matrix, "buttons"):
            for btn in pad_matrix.buttons:
                btn.suppress_forwarding = True
                btn.set_enabled(True)
