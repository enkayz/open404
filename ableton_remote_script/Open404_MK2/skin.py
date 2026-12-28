"""RGB / Velocity LED state palette for the Open404_MK2 Ableton Remote Script."""

from __future__ import annotations

try:
    from ableton.v3.control_surface import Skin as _AbletonSkin  # type: ignore[import-not-found]
    from ableton.v3.control_surface.colors import Basic, SimpleColor  # type: ignore[import-not-found]
except ImportError:
    class SimpleColor:  # type: ignore[no-redef]
        """Clean-room SimpleColor fallback when imported outside Ableton Live."""

        def __init__(self, midi_value: int) -> None:
            self.midi_value = midi_value

        def draw(self, interface: object) -> None:
            send = getattr(interface, "send_value", None)
            if callable(send):
                send(self.midi_value)

    class Basic:  # type: ignore[no-redef]
        """Clean-room Basic LED constants."""

        OFF = SimpleColor(0)
        ON = SimpleColor(127)
        HALF = SimpleColor(64)

    class _AbletonSkin:  # type: ignore[no-redef]
        """Minimal Skin dictionary wrapper mapping dot-names to colors."""

        def __init__(self, colors_cls: type) -> None:
            self._entries: dict[str, SimpleColor] = {}
            self._flatten(colors_cls, "")

        def _flatten(self, cls: type, prefix: str) -> None:
            for attr, val in vars(cls).items():
                if attr.startswith("_"):
                    continue
                full = f"{prefix}{attr}" if not prefix else f"{prefix}.{attr}"
                if isinstance(val, type):
                    self._flatten(val, full)
                else:
                    self._entries[full] = val

        def __getitem__(self, key: str) -> SimpleColor:
            return self._entries.get(key, Basic.OFF)


class Colors:
    """Velocity-indexed RGB LED palette matching SP-404MKII pad feedback."""

    class DefaultButton:
        On = SimpleColor(127)
        Off = SimpleColor(0)
        Disabled = SimpleColor(12)

    class Session:
        ClipStopped = SimpleColor(36)
        ClipTriggeredPlay = SimpleColor(78)
        ClipPlaying = SimpleColor(87)
        ClipTriggeredRecord = SimpleColor(5)
        ClipRecording = SimpleColor(9)
        NoScene = SimpleColor(0)
        Scene = SimpleColor(53)
        SceneTriggered = SimpleColor(96)
        StopClip = SimpleColor(21)
        StopClipTriggered = SimpleColor(45)
        Navigation = SimpleColor(67)

    class Modes:
        Session = SimpleColor(87)
        DrumChromatic = SimpleColor(41)
        DeviceMixer = SimpleColor(95)
        DJLooper = SimpleColor(117)
        Inactive = SimpleColor(16)

    class FXGuard:
        Active = SimpleColor(13)  # Amber/Yellow guard engaged for Open404_Bus_Recall
        Bypassed = SimpleColor(0)


skin = _AbletonSkin(Colors)
