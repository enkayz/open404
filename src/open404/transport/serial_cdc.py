"""Roland VID 0x0582 USB CDC ACM auto-discovery and read-only inspector."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from open404.core.constants import ROLAND_USB_VID, SP404MK2_USB_PID


class ReadOnlyViolationError(PermissionError):
    """Raised when attempting serial CDC writes without readonly=False and confirm=True."""


@dataclass(frozen=True, slots=True)
class CDCDeviceInfo:
    """Discovered USB CDC ACM serial port descriptor."""

    port: str
    vid: int | None
    pid: int | None
    description: str = ""

    @property
    def is_roland_sp404mk2(self) -> bool:
        return self.vid == ROLAND_USB_VID and (self.pid in (SP404MK2_USB_PID, None))


@runtime_checkable
class SerialTransportProtocol(Protocol):
    """Protocol implemented by both in-memory test mocks and pyserial adapters."""

    def read(self, size: int = 256) -> bytes:
        raise NotImplementedError("Subclasses must implement read")

    def write(self, data: bytes) -> int:
        raise NotImplementedError("Subclasses must implement write")

    def close(self) -> None:
        raise NotImplementedError("Subclasses must implement close")


class InMemoryCDCTransport:
    """Deterministic in-memory USB CDC serial transport for unit testing."""

    def __init__(self, rx_queue: list[bytes] | None = None) -> None:
        self._rx = bytearray(b"".join(rx_queue or []))
        self.tx_log: list[bytes] = []
        self.closed: bool = False

    def feed(self, data: bytes) -> None:
        self._rx.extend(data)

    def read(self, size: int = 256) -> bytes:
        chunk = bytes(self._rx[:size])
        del self._rx[:size]
        return chunk

    def write(self, data: bytes) -> int:
        payload = bytes(data)
        self.tx_log.append(payload)
        return len(payload)

    def close(self) -> None:
        self.closed = True


class PySerialCDCTransport:
    """Lazy-imported pyserial USB CDC ACM transport adapter."""

    def __init__(self, port: str, *, baudrate: int = 115200, timeout: float = 0.5) -> None:
        try:
            import serial  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "Optional dependency 'pyserial' is required for live USB CDC serial I/O. "
                "Install with: pip install 'open404-live[transport]'"
            ) from exc
        self._ser = serial.Serial(port=port, baudrate=baudrate, timeout=timeout)

    def read(self, size: int = 256) -> bytes:
        return bytes(self._ser.read(size))

    def write(self, data: bytes) -> int:
        return int(self._ser.write(data))

    def close(self) -> None:
        self._ser.close()


def discover_roland_cdc_devices(
    *,
    sysfs_root: Path = Path("/sys/class/tty"),
) -> list[CDCDeviceInfo]:
    """Auto-discover USB CDC ACM devices matching Roland VID 0x0582.

    Attempts `pyserial.tools.list_ports` first, then falls back cleanly to
    Linux sysfs inspection without requiring any third-party packages.
    """
    found: list[CDCDeviceInfo] = []
    seen_ports: set[str] = set()

    try:
        from serial.tools import list_ports  # type: ignore[import-not-found]

        for port_info in list_ports.comports():
            if port_info.vid == ROLAND_USB_VID:
                seen_ports.add(port_info.device)
                found.append(
                    CDCDeviceInfo(
                        port=port_info.device,
                        vid=port_info.vid,
                        pid=port_info.pid,
                        description=str(port_info.description or ""),
                    )
                )
    except ImportError:
        found = list(found)

    if sysfs_root.is_dir():
        for tty_dir in sorted(sysfs_root.glob("ttyACM*")):
            device_path = tty_dir / "device"
            if not device_path.exists():
                continue
            resolved = device_path.resolve()
            vid_file = resolved.parent / "idVendor"
            pid_file = resolved.parent / "idProduct"
            prod_file = resolved.parent / "product"
            if not vid_file.exists():
                continue
            try:
                vid = int(vid_file.read_text(encoding="ascii").strip(), 16)
                pid = (
                    int(pid_file.read_text(encoding="ascii").strip(), 16)
                    if pid_file.exists()
                    else None
                )
            except ValueError:
                continue
            if vid == ROLAND_USB_VID:
                port_name = f"/dev/{tty_dir.name}"
                if port_name not in seen_ports:
                    desc = (
                        prod_file.read_text(encoding="utf-8", errors="replace").strip()
                        if prod_file.exists()
                        else "Roland CDC ACM Device"
                    )
                    found.append(
                        CDCDeviceInfo(port=port_name, vid=vid, pid=pid, description=desc)
                    )
    return found


class SP404CDCInspector:
    """Safe read-only-by-default USB CDC inspector with explicit write guards."""

    def __init__(
        self,
        transport: SerialTransportProtocol,
        *,
        readonly: bool = True,
    ) -> None:
        self.transport = transport
        self.readonly = bool(readonly)

    def read_banner(self, max_bytes: int = 512) -> bytes:
        """Read non-destructively from the CDC stream."""
        return self.transport.read(max_bytes)

    def read_status_lines(self, max_bytes: int = 512) -> list[str]:
        raw = self.read_banner(max_bytes=max_bytes)
        text = raw.decode("utf-8", errors="replace")
        return [line.strip() for line in text.splitlines() if line.strip()]

    def send_command(
        self,
        payload: bytes,
        *,
        dry_run: bool = True,
        confirm: bool = False,
    ) -> int:
        """Write bytes ONLY when readonly=False, dry_run=False, and confirm=True."""
        if self.readonly:
            raise ReadOnlyViolationError(
                "CDC inspector is in readonly=True mode; destructive writes are blocked"
            )
        if dry_run or not confirm:
            return 0
        return self.transport.write(payload)

    def close(self) -> None:
        self.transport.close()
