"""Tests for drift-compensated 24 PPQN idle-safe clock, OSC 1.0 codec, and CDC guards."""

from __future__ import annotations

import asyncio
from pathlib import Path
import tempfile
import unittest

from open404.core.constants import (
    FX_CC_CTRL1,
    FX_CC_SELECT,
    MIDI_CLOCK_PPQN,
    MIDI_START,
    MIDI_STOP,
    MIDI_TIMING_CLOCK,
    ROLAND_USB_VID,
    SP404MK2_USB_PID,
)
from open404.transport.link_osc_daemon import (
    IdleSafeClockEngine,
    Open404BridgeDaemon,
    SimulatedLinkSession,
    decode_osc_packet,
    encode_osc_message,
)
from open404.transport.midi_driver import InMemoryMidiTransport, SP404MidiEngine
from open404.transport.serial_cdc import (
    InMemoryCDCTransport,
    ReadOnlyViolationError,
    SP404CDCInspector,
    discover_roland_cdc_devices,
)


class TestClockDriftAndOSC(unittest.TestCase):
    def test_idle_safe_clock_zero_cumulative_drift(self) -> None:
        midi = InMemoryMidiTransport()
        link = SimulatedLinkSession(tempo=120.0, quantum=4.0)
        clock = IdleSafeClockEngine(midi, link, idle_safe=True)

        # Simulate 60.0 seconds at irregular polling intervals (jittered dt)
        t = 100.0
        for step_idx in range(3000):
            jitter = 0.017 if step_idx % 2 == 0 else 0.023
            t += jitter
            clock.step(t)
        # Snap to exact end time t = 160.0s (120 beats @ 120 BPM => 2880 ticks)
        clock.step(160.0)
        # Stopped/idle state still emitted steady 0xF8 pulses (zero fallback!)
        self.assertEqual(clock.starts_sent, 0)
        self.assertEqual(clock.stops_sent, 0)
        # Expected ticks across (100.0, 160.0]: exact 120 BPM * 1 min * 24 PPQN = 2,880
        self.assertGreaterEqual(clock.clocks_sent, 120 * MIDI_CLOCK_PPQN - 1)
        self.assertLessEqual(clock.clocks_sent, 120 * MIDI_CLOCK_PPQN + 2)
        self.assertTrue(all(msg == bytes((MIDI_TIMING_CLOCK,)) for msg in midi.sent))

    def test_quantized_start_and_stop_messages(self) -> None:
        midi = InMemoryMidiTransport()
        link = SimulatedLinkSession(tempo=120.0, quantum=4.0)
        clock = IdleSafeClockEngine(midi, link, idle_safe=True)
        clock.step(0.0)
        link.set_playing(True, 0.25)
        emitted_all: list[int] = []
        for i in range(1, 50):
            emitted_all.extend(clock.step(0.25 + i * 0.05))
        self.assertIn(MIDI_START, emitted_all)
        link.set_playing(False, 3.0)
        stop_emitted = clock.step(3.0)
        self.assertIn(MIDI_STOP, stop_emitted)

    def test_osc_codec_and_asyncio_udp_daemon_roundtrip(self) -> None:
        pkt = encode_osc_message("/sp404/bus/1/ctrl/1", 99)
        addr, args = decode_osc_packet(pkt)
        self.assertEqual(addr, "/sp404/bus/1/ctrl/1")
        self.assertEqual(args, [99])

        pkt_mixed = encode_osc_message("/sp404/info", 42, 124.5, "OK")
        addr2, args2 = decode_osc_packet(pkt_mixed)
        self.assertEqual(addr2, "/sp404/info")
        self.assertEqual(args2[0], 42)
        self.assertAlmostEqual(args2[1], 124.5, places=3)
        self.assertEqual(args2[2], "OK")

        async def _run_udp_test() -> None:
            midi = InMemoryMidiTransport()
            engine = SP404MidiEngine(midi)
            link = SimulatedLinkSession(tempo=120.0)
            daemon = Open404BridgeDaemon(engine, link, osc_host="127.0.0.1", osc_port=0)
            port = await daemon.start()

            loop = asyncio.get_running_loop()
            client_tx, _ = await loop.create_datagram_endpoint(
                asyncio.DatagramProtocol,
                remote_addr=("127.0.0.1", port),
            )
            client_tx.sendto(encode_osc_message("/sp404/bus/1/fx", 14))
            client_tx.sendto(encode_osc_message("/sp404/bus/1/ctrl/1", 73))
            client_tx.sendto(encode_osc_message("/sp404/tempo", 132.0))
            await asyncio.sleep(0.05)

            client_tx.close()
            daemon.stop()

            self.assertEqual(engine.buses[0].effect_id, 14)
            self.assertEqual(engine.buses[0].ctrl1, 73)
            self.assertAlmostEqual(link.tempo, 132.0, places=2)
            self.assertIn(bytes((0xB0, FX_CC_SELECT, 14)), midi.sent)
            self.assertIn(bytes((0xB0, FX_CC_CTRL1, 73)), midi.sent)

        asyncio.run(_run_udp_test())

    def test_cdc_readonly_guard_and_sysfs_discovery(self) -> None:
        cdc_tx = InMemoryCDCTransport([b"SP404MKII FW 5.52\nREADY\n"])
        ro_inspector = SP404CDCInspector(cdc_tx)  # Default readonly=True
        self.assertEqual(ro_inspector.read_status_lines(), ["SP404MKII FW 5.52", "READY"])
        with self.assertRaises(ReadOnlyViolationError):
            ro_inspector.send_command(b"WRITE_TEST", dry_run=False, confirm=True)

        rw_inspector = SP404CDCInspector(cdc_tx, readonly=False)
        self.assertEqual(rw_inspector.send_command(b"TEST", dry_run=True, confirm=False), 0)
        self.assertEqual(rw_inspector.send_command(b"TEST", dry_run=False, confirm=True), 4)
        self.assertEqual(cdc_tx.tx_log, [b"TEST"])

        # Mock Linux sysfs directory matching Roland VID 0x0582 / PID 0x02E7
        with tempfile.TemporaryDirectory() as tmp:
            sysfs = Path(tmp) / "tty"
            usb_parent = Path(tmp) / "usb1"
            iface_dir = usb_parent / "1-1:1.0"
            tty_dir = sysfs / "ttyACM0"
            iface_dir.mkdir(parents=True)
            tty_dir.mkdir(parents=True)
            (usb_parent / "idVendor").write_text(f"{ROLAND_USB_VID:04x}\n", encoding="ascii")
            (usb_parent / "idProduct").write_text(f"{SP404MK2_USB_PID:04x}\n", encoding="ascii")
            (usb_parent / "product").write_text("SP-404MKII\n", encoding="ascii")
            (tty_dir / "device").symlink_to(iface_dir)

            devices = discover_roland_cdc_devices(sysfs_root=sysfs)
            self.assertEqual(len(devices), 1)
            self.assertTrue(devices[0].is_roland_sp404mk2)
            self.assertEqual(devices[0].port, "/dev/ttyACM0")


if __name__ == "__main__":
    unittest.main()
