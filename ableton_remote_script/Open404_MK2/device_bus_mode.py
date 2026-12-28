"""Mode 3 (Device/Mixer CTRL 1-3 + Hardware FX Guard) and Mode 4 (DJ & Looper)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

FX_GUARD_DEVICE_TOKEN = "open404_bus_recall"
FX_BUS_WIRE_CHANNELS = (0, 1, 2, 3, 4)
FX_CTRL_CCS = (16, 17, 18)


@dataclass
class DeviceBusState:
    """Observable state of dynamic CTRL 1-3 routing and Hardware FX Guard."""

    mixer_layer: bool = False
    fx_guard_active: bool = False
    bound_target_names: tuple[str, str, str] = ("", "", "")


class DeviceAndBusModeComponent:
    """Mode 3: Dynamic CTRL 1-3 binding with automatic Hardware FX Bus guard."""

    def __init__(self, surface: Any) -> None:
        self.surface = surface
        self.enabled: bool = False
        self.state = DeviceBusState()

    def _song(self) -> Any:
        song = getattr(self.surface, "song", None)
        return song() if callable(song) else song

    def _selected_track(self) -> Any:
        song = self._song()
        view = getattr(song, "view", None) if song is not None else None
        return getattr(view, "selected_track", None) if view is not None else None

    def _selected_device(self) -> Any:
        track = self._selected_track()
        view = getattr(track, "view", None) if track is not None else None
        return getattr(view, "selected_device", None) if view is not None else None

    def check_hardware_fx_guard(self) -> bool:
        """Detect Open404_Bus_Recall on the selected track and engage CC pass-through guard."""
        device = self._selected_device()
        track = self._selected_track()
        names: list[str] = []
        if device is not None:
            names.append(str(getattr(device, "name", "")))
            names.append(str(getattr(device, "class_name", "")))
        if track is not None:
            for dev in getattr(track, "devices", []):
                if dev is device:
                    names.append(str(getattr(dev, "name", "")))
        engaged = any(FX_GUARD_DEVICE_TOKEN in n.lower() for n in names)
        self.state.fx_guard_active = engaged
        if engaged and hasattr(self.surface, "show_message"):
            self.surface.show_message(
                "Hardware FX Guard ON: Ch 1-5 CC 16-18 passed directly to SP-404MKII"
            )
        return engaged

    def set_mixer_layer(self, active: bool) -> None:
        self.state.mixer_layer = bool(active)
        if self.state.mixer_layer:
            self.state.bound_target_names = ("Track Volume", "Track Pan", "Send A")
        else:
            dev = self._selected_device()
            params = list(getattr(dev, "parameters", [])) if dev is not None else []
            labels = []
            for idx in (1, 2, 3):
                if idx < len(params):
                    labels.append(str(getattr(params[idx], "name", f"Param {idx}")))
                else:
                    labels.append(f"Param {idx}")
            self.state.bound_target_names = (labels[0], labels[1], labels[2])

    def handle_ctrl_cc(self, wire_channel: int, cc_number: int, value: int) -> str:
        """Route CTRL 1-3 (CC 16-18) to Device Params, Mixer, or guarded hardware FX."""
        if not self.enabled or cc_number not in FX_CTRL_CCS:
            return "ignored"
        guard_on = self.check_hardware_fx_guard()
        if guard_on and wire_channel in FX_BUS_WIRE_CHANNELS:
            return f"guarded_passthrough:ch{wire_channel + 1}:cc{cc_number}={value}"

        idx = FX_CTRL_CCS.index(cc_number)
        norm = max(0.0, min(1.0, value / 127.0))
        track = self._selected_track()
        if self.state.mixer_layer and track is not None:
            mixer = getattr(track, "mixer_device", None)
            if mixer is not None:
                if idx == 0 and hasattr(mixer, "volume"):
                    mixer.volume.value = norm
                    return f"mixer_volume:{norm:.3f}"
                if idx == 1 and hasattr(mixer, "panning"):
                    mixer.panning.value = norm * 2.0 - 1.0
                    return f"mixer_pan:{norm * 2.0 - 1.0:.3f}"
                if idx == 2:
                    sends = getattr(mixer, "sends", [])
                    if sends:
                        sends[0].value = norm
                        return f"mixer_send_a:{norm:.3f}"
        else:
            dev = self._selected_device()
            params = list(getattr(dev, "parameters", [])) if dev is not None else []
            param_idx = idx + 1  # Parameter 0 is Device On; 1..3 are first three controls
            if param_idx < len(params):
                p = params[param_idx]
                p_min = float(getattr(p, "min", 0.0))
                p_max = float(getattr(p, "max", 1.0))
                scaled = p_min + norm * (p_max - p_min)
                p.value = scaled
                return f"device_param:{param_idx}:{scaled:.3f}"
        return f"unbound:ctrl{idx + 1}={value}"


class DJAndLooperTransportComponent:
    """Mode 4: Maps SP-404 DJ & Looper CCs to Live Transport, Crossfader & Undo/Redo."""

    def __init__(self, surface: Any) -> None:
        self.surface = surface
        self.enabled: bool = False
        self.deck1_volume: float = 0.8
        self.deck2_volume: float = 0.8
        self.crossfader: float = 0.0
        self.play_rate: float = 1.0
        self.last_action: str = ""

    def _song(self) -> Any:
        song = getattr(self.surface, "song", None)
        return song() if callable(song) else song

    def handle_cc(self, wire_channel: int, cc_number: int, value: int) -> str:
        if not self.enabled:
            return "ignored"
        song = self._song()
        norm = max(0.0, min(1.0, value / 127.0))

        if cc_number == 7 and wire_channel == 0:
            self.deck1_volume = norm
            self.last_action = f"deck1_vol:{norm:.3f}"
            return self.last_action
        if cc_number == 7 and wire_channel == 1:
            self.deck2_volume = norm
            self.last_action = f"deck2_vol:{norm:.3f}"
            return self.last_action
        if cc_number == 8 and wire_channel == 0:
            self.crossfader = norm * 2.0 - 1.0
            master = getattr(song, "master_track", None) if song is not None else None
            mixer = getattr(master, "mixer_device", None) if master is not None else None
            xf = getattr(mixer, "crossfader", None) if mixer is not None else None
            if xf is not None:
                xf.value = self.crossfader
            self.last_action = f"crossfader:{self.crossfader:.3f}"
            return self.last_action
        if cc_number == 24 and value > 0:
            if song is not None and hasattr(song, "nudge_up"):
                song.nudge_up = True
            self.last_action = "nudge_up"
            return self.last_action
        if cc_number == 25 and value > 0:
            if song is not None and hasattr(song, "nudge_down"):
                song.nudge_down = True
            self.last_action = "nudge_down"
            return self.last_action
        if cc_number == 26 and value > 0:
            if song is not None and hasattr(song, "tempo"):
                song.tempo = min(200.0, float(song.tempo) + 0.5)
            self.last_action = "bpm_plus"
            return self.last_action
        if cc_number == 27 and value > 0:
            if song is not None and hasattr(song, "tempo"):
                song.tempo = max(40.0, float(song.tempo) - 0.5)
            self.last_action = "bpm_minus"
            return self.last_action
        if cc_number == 86 and value == 127:
            self.play_rate = 1.0
            self.last_action = "looper_reset_tempo"
            return self.last_action
        if cc_number == 87 and value == 127:
            self.last_action = "looper_delete"
            return self.last_action
        if cc_number == 88 and value == 127:
            if song is not None:
                song.record_mode = not bool(getattr(song, "record_mode", False))
            self.last_action = "record_toggle"
            return self.last_action
        if cc_number == 89 and value == 127:
            if song is not None:
                song.session_record = not bool(getattr(song, "session_record", False))
            self.last_action = "session_overdub_toggle"
            return self.last_action
        if cc_number == 90:
            self.play_rate = 0.5 + norm * 1.5
            self.last_action = f"looper_play_rate:{self.play_rate:.3f}"
            return self.last_action
        if cc_number == 91:
            if value >= 64:
                if song is not None and hasattr(song, "undo"):
                    song.undo()
                self.last_action = "undo"
            else:
                if song is not None and hasattr(song, "redo"):
                    song.redo()
                self.last_action = "redo"
            return self.last_action
        return "unhandled"
