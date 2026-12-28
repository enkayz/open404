"""Safe SysEx identity handshake & Live status bar feedback for Open404_MK2."""

from __future__ import annotations

from dataclasses import dataclass

# Universal MIDI Device Inquiry (Identity Request)
SYSEX_IDENTITY_REQUEST: tuple[int, ...] = (0xF0, 0x7E, 0x7F, 0x06, 0x01, 0xF7)

# Roland Corporation manufacturer ID & SP-404MKII family signature
ROLAND_SYSEX_ID: int = 0x41
SP404MK2_FAMILY_LSB: int = 0x3D
SP404MK2_FAMILY_MSB: int = 0x03

_PORT_TOKENS: tuple[str, ...] = ("sp-404", "sp404", "404mkii", "404mk2", "open404")


@dataclass(frozen=True, slots=True)
class HandshakeResult:
    """Decoded Universal Identity Reply payload from an SP-404MKII port."""

    recognized: bool
    manufacturer_id: int
    device_id: int
    family_lsb: int
    family_msb: int
    firmware_version: str
    raw_bytes: tuple[int, ...]


def is_sp404_port_name(port_name: str) -> bool:
    """Return True if a MIDI port label likely corresponds to an SP-404MKII."""
    lowered = port_name.strip().lower()
    return any(tok in lowered for tok in _PORT_TOKENS)


def select_safe_ports(
    input_ports: list[str],
    output_ports: list[str],
) -> tuple[str | None, str | None]:
    """Return the first safely matching (input_port, output_port) pair."""
    in_match = next((p for p in input_ports if is_sp404_port_name(p)), None)
    out_match = next((p for p in output_ports if is_sp404_port_name(p)), None)
    return in_match, out_match


def build_identity_reply(
    *,
    device_id: int = 0x10,
    fw_major: int = 5,
    fw_minor: int = 5,
    fw_patch: int = 2,
) -> tuple[int, ...]:
    """Construct a valid Roland SP-404MKII Universal Identity Reply for testing."""
    return (
        0xF0,
        0x7E,
        device_id & 0x7F,
        0x06,
        0x02,
        ROLAND_SYSEX_ID,
        SP404MK2_FAMILY_LSB,
        SP404MK2_FAMILY_MSB,
        0x00,
        0x00,
        fw_major & 0x7F,
        fw_minor & 0x7F,
        fw_patch & 0x7F,
        0x00,
        0xF7,
    )


def parse_identity_reply(sysex_bytes: tuple[int, ...] | list[int] | bytes) -> HandshakeResult | None:
    """Validate and decode a Universal Device Identity Reply SysEx frame."""
    data = tuple(int(b) & 0xFF for b in sysex_bytes)
    if len(data) < 15:
        return None
    if data[0] != 0xF0 or data[-1] != 0xF7:
        return None
    if data[1] != 0x7E or data[3] != 0x06 or data[4] != 0x02:
        return None
    device_id = data[2]
    mfg_id = data[5]
    fam_lsb = data[6]
    fam_msb = data[7]
    fw_major, fw_minor, fw_patch = data[10], data[11], data[12]
    recognized = (
        mfg_id == ROLAND_SYSEX_ID
        and fam_lsb == SP404MK2_FAMILY_LSB
        and fam_msb == SP404MK2_FAMILY_MSB
    )
    return HandshakeResult(
        recognized=recognized,
        manufacturer_id=mfg_id,
        device_id=device_id,
        family_lsb=fam_lsb,
        family_msb=fam_msb,
        firmware_version=f"{fw_major}.{fw_minor:02d}.{fw_patch}",
        raw_bytes=data,
    )


def format_status_message(
    result: HandshakeResult | None,
    *,
    mode_name: str = "SESSION_CLIP_MATRIX",
    port_name: str = "",
) -> str:
    """Format an Ableton Live bottom status bar banner message."""
    if result is not None and result.recognized:
        return f"Open404_MK2 connected (FW v{result.firmware_version}) | Mode: {mode_name}"
    if port_name:
        return f"Open404_MK2 ready on '{port_name}' | Mode: {mode_name}"
    return f"Open404_MK2 initialized (awaiting SP-404MKII) | Mode: {mode_name}"
