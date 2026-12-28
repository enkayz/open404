"""Ableton Live 11/12 v3 Remote Script for use with Roland SP-404MKII.

Install this folder into:
  ~/Music/Ableton/User Library/Remote Scripts/Open404_MK2

Not affiliated with or endorsed by Roland Corporation or Ableton AG.
"""

from __future__ import annotations

from typing import Any

from .device_bus_mode import DJAndLooperTransportComponent, DeviceAndBusModeComponent
from .elements import Elements
from .session_ring import InstrumentPassthroughComponent, Open404SessionRingComponent
from .skin import skin
from .sysex_handshake import (
    SYSEX_IDENTITY_REQUEST,
    format_status_message,
    parse_identity_reply,
    select_safe_ports,
)

MODE_SESSION = "SESSION_CLIP_MATRIX"
MODE_INSTRUMENT = "DRUM_AND_CHROMATIC"
MODE_DEVICE_MIXER = "DEVICE_AND_MIXER"
MODE_DJ_LOOPER = "DJ_AND_LOOPER_TRANSPORT"

MODE_ORDER: tuple[str, ...] = (
    MODE_SESSION,
    MODE_INSTRUMENT,
    MODE_DEVICE_MIXER,
    MODE_DJ_LOOPER,
)

try:
    from ableton.v3.control_surface import (  # type: ignore[import-not-found]
        ControlSurface,
        ControlSurfaceSpecification,
        create_skin,
    )
    from ableton.v3.control_surface.capabilities import (  # type: ignore[import-not-found]
        CONTROLLER_ID_KEY,
        NOTES_CC,
        PORTS_KEY,
        SCRIPT,
        SYNC,
        controller_id,
        inport,
        outport,
    )

    def get_capabilities() -> dict[str, Any]:
        return {
            CONTROLLER_ID_KEY: controller_id(
                vendor_id=0x0582,
                product_ids=[0x02E7],
                model_name=["SP-404MKII"],
            ),
            PORTS_KEY: [
                inport(props=[NOTES_CC, SCRIPT, SYNC]),
                outport(props=[NOTES_CC, SCRIPT, SYNC]),
            ],
        }

    USING_ABLETON_V3 = True
except ImportError:
    USING_ABLETON_V3 = False

    class ControlSurfaceSpecification:  # type: ignore[no-redef]
        """Clean-room specification base for offline unit testing."""

        elements_type: type = Elements
        control_surface_skin: Any = skin
        num_tracks: int = 4
        num_scenes: int = 4
        identity_request: tuple[int, ...] = SYSEX_IDENTITY_REQUEST

    class ControlSurface:  # type: ignore[no-redef]
        """Clean-room ableton.v3 ControlSurface base for offline unit testing."""

        def __init__(self, specification: Any = None, c_instance: Any = None) -> None:
            self.specification = specification
            self._c_instance = c_instance
            self.elements = Elements()
            self.messages: list[str] = []
            self.feedback_channels: list[int] = []
            self.session_highlight: tuple[int, int, int, int, bool] | None = None
            self.sent_sysex: list[tuple[int, ...]] = []

        def song(self) -> Any:
            if self._c_instance is not None and hasattr(self._c_instance, "song"):
                s = self._c_instance.song
                return s() if callable(s) else s
            return None

        def show_message(self, message: str) -> None:
            self.messages.append(message)

        def set_feedback_channels(self, channels: list[int]) -> None:
            self.feedback_channels = list(channels)

        def set_session_highlight(
            self,
            track_offset: int,
            scene_offset: int,
            width: int,
            height: int,
            include_return_tracks: bool,
        ) -> None:
            self.session_highlight = (
                track_offset,
                scene_offset,
                width,
                height,
                include_return_tracks,
            )

        def send_midi(self, midi_bytes: tuple[int, ...]) -> None:
            self.sent_sysex.append(tuple(midi_bytes))

    def create_skin(skin_obj: Any = None, colors: Any = None) -> Any:
        return skin_obj if skin_obj is not None else skin

    def get_capabilities() -> dict[str, Any]:
        return {
            "controller_id": {"vendor_id": 0x0582, "product_ids": [0x02E7]},
            "ports": ["SP-404MKII"],
        }


class Specification(ControlSurfaceSpecification):
    """ControlSurfaceSpecification binding Elements, Skin, and 4x4 Session Ring."""

    elements_type = Elements
    control_surface_skin = skin
    num_tracks = 4
    num_scenes = 4
    identity_request = SYSEX_IDENTITY_REQUEST
    include_returns = False


class Open404ControlSurface(ControlSurface):
    """Unified 4-mode Control Surface for SP-404MKII <-> Ableton Live 11/12."""

    def __init__(self, c_instance: Any = None) -> None:
        spec = Specification()
        super().__init__(specification=spec, c_instance=c_instance)
        self.elements: Elements = getattr(self, "elements", Elements())
        self.session_ring = Open404SessionRingComponent(self, width=4, height=4)
        self.instrument_mode = InstrumentPassthroughComponent(self)
        self.device_bus_mode = DeviceAndBusModeComponent(self)
        self.dj_looper_mode = DJAndLooperTransportComponent(self)
        self.selected_mode: str = MODE_SESSION
        self.sub_pad_held: bool = False
        self.handshake_result = None
        self.set_mode(MODE_SESSION)
        banner = format_status_message(None, mode_name=self.selected_mode)
        self.show_message(banner)

    def perform_safe_handshake(
        self,
        input_ports: list[str],
        output_ports: list[str],
        reply_bytes: tuple[int, ...] | list[int] | bytes | None = None,
    ) -> tuple[str | None, str | None]:
        """Select matching SP-404MKII ports, emit identity inquiry, and decode reply."""
        in_port, out_port = select_safe_ports(input_ports, output_ports)
        if out_port is not None and hasattr(self, "send_midi"):
            self.send_midi(SYSEX_IDENTITY_REQUEST)
        if reply_bytes is not None:
            self.handshake_result = parse_identity_reply(reply_bytes)
        self.show_message(
            format_status_message(
                self.handshake_result,
                mode_name=self.selected_mode,
                port_name=in_port or out_port or "",
            )
        )
        return in_port, out_port

    def set_mode(self, mode_name: str) -> None:
        """Switch active mode among the 4 contract-defined layers."""
        if mode_name not in MODE_ORDER:
            raise ValueError(f"Unknown mode {mode_name!r}; expected one of {MODE_ORDER}")
        self.selected_mode = mode_name
        self.session_ring.enabled = mode_name == MODE_SESSION
        self.device_bus_mode.enabled = mode_name == MODE_DEVICE_MIXER
        self.dj_looper_mode.enabled = mode_name == MODE_DJ_LOOPER

        if mode_name == MODE_INSTRUMENT:
            self.instrument_mode.activate()
        else:
            self.instrument_mode.deactivate()

        if mode_name == MODE_SESSION:
            self.session_ring.refresh_leds()
        elif mode_name == MODE_DEVICE_MIXER:
            self.device_bus_mode.check_hardware_fx_guard()
        self.show_message(format_status_message(self.handshake_result, mode_name=mode_name))

    def set_sub_pad(self, held: bool) -> None:
        self.sub_pad_held = bool(held)
        self.session_ring.set_sub_pad_held(self.sub_pad_held)
        if self.selected_mode == MODE_DEVICE_MIXER:
            self.device_bus_mode.set_mixer_layer(self.sub_pad_held)

    def handle_pad_press(self, pad_number: int) -> str:
        """Route pad press (1..16); SUB PAD + Pads 1..4 switch Modes 1..4."""
        if self.sub_pad_held and 1 <= pad_number <= 4:
            target = MODE_ORDER[pad_number - 1]
            self.set_mode(target)
            return f"mode:{target}"
        if self.selected_mode == MODE_SESSION:
            return self.session_ring.handle_pad_press(pad_number)
        if self.selected_mode == MODE_INSTRUMENT:
            return f"passthrough_pad:{pad_number}"
        return f"{self.selected_mode}:pad:{pad_number}"

    def handle_cc(self, wire_channel: int, cc_number: int, value: int) -> str:
        """Route incoming CCs through SUB PAD, Device/FX Guard, or DJ/Looper modes."""
        if cc_number == 116:
            self.set_sub_pad(value >= 64)
            return f"sub_pad:{self.sub_pad_held}"
        if self.selected_mode == MODE_DEVICE_MIXER:
            return self.device_bus_mode.handle_ctrl_cc(wire_channel, cc_number, value)
        if self.selected_mode == MODE_DJ_LOOPER:
            return self.dj_looper_mode.handle_cc(wire_channel, cc_number, value)
        return "ignored"


def create_instance(c_instance: Any) -> Open404ControlSurface:
    """Ableton Live entry point returning the initialized Control Surface."""
    return Open404ControlSurface(c_instance=c_instance)


__all__ = [
    "MODE_DEVICE_MIXER",
    "MODE_DJ_LOOPER",
    "MODE_INSTRUMENT",
    "MODE_ORDER",
    "MODE_SESSION",
    "Open404ControlSurface",
    "Specification",
    "USING_ABLETON_V3",
    "create_instance",
    "get_capabilities",
]
