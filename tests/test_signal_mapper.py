"""Tests for signal_mapper.py"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from signal_mapper import (
    Band, scan_path, parse_subghz, parse_nfc, parse_rfid, parse_ir, parse_ble,
)

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


class TestSubGhzParser(unittest.TestCase):
    def test_parse_garage(self):
        devices = parse_subghz(EXAMPLES / "garage_door.sub")
        self.assertEqual(len(devices), 1)
        d = devices[0]
        self.assertEqual(d.band, Band.SUBGHZ)
        self.assertEqual(d.protocol, "Princeton")
        self.assertIn("433.92", d.frequency)
        self.assertIn("A1 B2 C3", d.device_id)

    def test_parse_weather(self):
        devices = parse_subghz(EXAMPLES / "weather_sensor.sub")
        self.assertEqual(len(devices), 1)
        self.assertEqual(devices[0].protocol, "Oregon2")
        self.assertIn("315.00", devices[0].frequency)


class TestNfcParser(unittest.TestCase):
    def test_parse_badge(self):
        devices = parse_nfc(EXAMPLES / "office_badge.nfc")
        self.assertEqual(len(devices), 1)
        d = devices[0]
        self.assertEqual(d.band, Band.NFC)
        self.assertEqual(d.protocol, "NTAG215")
        self.assertEqual(d.frequency, "13.56 MHz")
        self.assertIn("04 A1 B2", d.device_id)


class TestRfidParser(unittest.TestCase):
    def test_parse_access_card(self):
        devices = parse_rfid(EXAMPLES / "access_card.rfid")
        self.assertEqual(len(devices), 1)
        d = devices[0]
        self.assertEqual(d.band, Band.RFID)
        self.assertEqual(d.protocol, "EM4100")
        self.assertEqual(d.frequency, "125 kHz")


class TestIrParser(unittest.TestCase):
    def test_parse_tv_remote(self):
        devices = parse_ir(EXAMPLES / "tv_remote.ir")
        self.assertTrue(len(devices) >= 3)
        protocols = {d.protocol for d in devices}
        self.assertIn("NEC", protocols)
        self.assertIn("Samsung32", protocols)


class TestBleParser(unittest.TestCase):
    def test_parse_ble_log(self):
        devices = parse_ble(EXAMPLES / "ble_scan.ble")
        self.assertEqual(len(devices), 4)
        names = [d.device_id for d in devices]
        self.assertTrue(any("FitBand" in n for n in names))
        self.assertTrue(any("AirTag" in n for n in names))


class TestScanDirectory(unittest.TestCase):
    def test_scan_examples(self):
        devices = scan_path(EXAMPLES)
        bands = {d.band for d in devices}
        self.assertIn(Band.SUBGHZ, bands)
        self.assertIn(Band.NFC, bands)
        self.assertIn(Band.RFID, bands)
        self.assertIn(Band.IR, bands)
        self.assertIn(Band.BLE, bands)
        self.assertTrue(len(devices) >= 9)


if __name__ == "__main__":
    unittest.main()
