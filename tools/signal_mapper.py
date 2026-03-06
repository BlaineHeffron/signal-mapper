#!/usr/bin/env python3
"""Multi-band wireless device scanner and mapper for Flipper Zero captures."""

import argparse
import json
import os
import sys
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional


class Band(str, Enum):
    SUBGHZ = "subghz"
    NFC = "nfc"
    RFID = "rfid"
    IR = "ir"
    BLE = "ble"


EXTENSION_MAP = {
    ".sub": Band.SUBGHZ,
    ".nfc": Band.NFC,
    ".rfid": Band.RFID,
    ".ir": Band.IR,
    ".ble": Band.BLE,
}


@dataclass
class Device:
    band: str
    protocol: str = "Unknown"
    frequency: str = ""
    device_id: str = ""
    signal_meta: dict = field(default_factory=dict)
    first_seen: str = ""
    last_seen: str = ""
    source_file: str = ""
    notes: str = ""

    @property
    def display_name(self) -> str:
        parts = [self.band.upper()]
        if self.protocol and self.protocol != "Unknown":
            parts.append(self.protocol)
        if self.device_id:
            parts.append(self.device_id)
        elif self.frequency:
            parts.append(self.frequency)
        return " | ".join(parts)


# ---------------------------------------------------------------------------
# Parsers — one per band
# ---------------------------------------------------------------------------

def parse_key_value_block(text: str) -> dict:
    """Parse Flipper's Key: Value format into a dict."""
    result = {}
    for line in text.splitlines():
        line = line.strip()
        if ":" in line:
            key, _, value = line.partition(":")
            result[key.strip()] = value.strip()
    return result


def parse_subghz(path: Path) -> list[Device]:
    """Parse a .sub file. Each file is typically one captured signal."""
    text = path.read_text(errors="replace")
    kv = parse_key_value_block(text)

    protocol = kv.get("Protocol", kv.get("Preset", "Unknown"))
    frequency = kv.get("Frequency", "")
    if frequency and frequency.isdigit():
        freq_mhz = int(frequency) / 1_000_000
        frequency = f"{freq_mhz:.2f} MHz"

    device_id = kv.get("Key", kv.get("Bit", ""))
    modulation = kv.get("Preset", "")

    meta = {}
    if modulation:
        meta["preset"] = modulation
    if "Bit" in kv:
        meta["bits"] = kv["Bit"]
    if "TE" in kv:
        meta["te"] = kv["TE"]

    mtime = datetime.fromtimestamp(path.stat().st_mtime).isoformat()

    return [Device(
        band=Band.SUBGHZ,
        protocol=protocol,
        frequency=frequency,
        device_id=device_id,
        signal_meta=meta,
        first_seen=mtime,
        last_seen=mtime,
        source_file=str(path),
    )]


def parse_nfc(path: Path) -> list[Device]:
    """Parse a .nfc file."""
    text = path.read_text(errors="replace")
    kv = parse_key_value_block(text)

    device_type = kv.get("Device type", "Unknown")
    uid = kv.get("UID", "")
    atqa = kv.get("ATQA", "")
    sak = kv.get("SAK", "")

    meta = {}
    if atqa:
        meta["atqa"] = atqa
    if sak:
        meta["sak"] = sak
    if "Data format version" in kv:
        meta["format_version"] = kv["Data format version"]

    mtime = datetime.fromtimestamp(path.stat().st_mtime).isoformat()

    return [Device(
        band=Band.NFC,
        protocol=device_type,
        frequency="13.56 MHz",
        device_id=uid,
        signal_meta=meta,
        first_seen=mtime,
        last_seen=mtime,
        source_file=str(path),
    )]


def parse_rfid(path: Path) -> list[Device]:
    """Parse a .rfid file."""
    text = path.read_text(errors="replace")
    kv = parse_key_value_block(text)

    protocol = kv.get("Key type", kv.get("Protocol", "Unknown"))
    data = kv.get("Data", "")

    mtime = datetime.fromtimestamp(path.stat().st_mtime).isoformat()

    return [Device(
        band=Band.RFID,
        protocol=protocol,
        frequency="125 kHz",
        device_id=data,
        signal_meta={},
        first_seen=mtime,
        last_seen=mtime,
        source_file=str(path),
    )]


def parse_ir(path: Path) -> list[Device]:
    """Parse a .ir file. May contain multiple buttons/signals."""
    text = path.read_text(errors="replace")
    devices = []
    mtime = datetime.fromtimestamp(path.stat().st_mtime).isoformat()

    # IR files can have multiple "name:" blocks
    current_block: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#") or stripped == "":
            if current_block:
                # flush previous block
                kv = parse_key_value_block("\n".join(current_block))
                if kv.get("name"):
                    devices.append(_ir_device_from_kv(kv, path, mtime))
                current_block = []
            continue
        # Skip file-level header keys
        if stripped.startswith("Filetype:") or stripped.startswith("Version:"):
            continue
        if stripped.lower().startswith("name:") and current_block:
            kv = parse_key_value_block("\n".join(current_block))
            devices.append(_ir_device_from_kv(kv, path, mtime))
            current_block = []
        current_block.append(stripped)

    if current_block:
        kv = parse_key_value_block("\n".join(current_block))
        if kv.get("name"):
            devices.append(_ir_device_from_kv(kv, path, mtime))

    return devices


def _ir_device_from_kv(kv: dict, path: Path, mtime: str) -> Device:
    protocol = kv.get("protocol", kv.get("type", "Unknown"))
    name = kv.get("name", "")
    address = kv.get("address", "")
    command = kv.get("command", "")

    meta = {}
    if address:
        meta["address"] = address
    if command:
        meta["command"] = command
    if "frequency" in kv:
        meta["carrier_freq"] = kv["frequency"]
    if "duty_cycle" in kv:
        meta["duty_cycle"] = kv["duty_cycle"]

    device_id = name
    if address:
        device_id = f"{name} (addr:{address})"

    return Device(
        band=Band.IR,
        protocol=protocol,
        frequency="IR",
        device_id=device_id,
        signal_meta=meta,
        first_seen=mtime,
        last_seen=mtime,
        source_file=str(path),
    )


def parse_ble(path: Path) -> list[Device]:
    """Parse a BLE log or .ble capture file.

    BLE captures from Flipper are typically serial logs.
    We look for MAC addresses and names in common log formats.
    """
    text = path.read_text(errors="replace")
    devices = []
    mtime = datetime.fromtimestamp(path.stat().st_mtime).isoformat()
    seen_macs: set[str] = set()

    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue

        kv = parse_key_value_block(line)
        mac = kv.get("MAC", kv.get("Address", kv.get("mac", "")))
        name = kv.get("Name", kv.get("name", ""))
        rssi = kv.get("RSSI", kv.get("rssi", ""))

        if not mac:
            import re
            mac_match = re.search(r'([0-9A-Fa-f]{2}[:\-]){5}[0-9A-Fa-f]{2}', line)
            if mac_match:
                mac = mac_match.group(0)

        if not mac:
            continue
        if mac in seen_macs:
            continue
        seen_macs.add(mac)

        meta = {}
        if rssi:
            meta["rssi"] = rssi
        if name:
            meta["name"] = name

        devices.append(Device(
            band=Band.BLE,
            protocol="BLE",
            frequency="2.4 GHz",
            device_id=f"{name} ({mac})" if name else mac,
            signal_meta=meta,
            first_seen=mtime,
            last_seen=mtime,
            source_file=str(path),
        ))

    return devices


PARSERS = {
    Band.SUBGHZ: parse_subghz,
    Band.NFC: parse_nfc,
    Band.RFID: parse_rfid,
    Band.IR: parse_ir,
    Band.BLE: parse_ble,
}


# ---------------------------------------------------------------------------
# Scanner
# ---------------------------------------------------------------------------

def scan_path(target: Path) -> list[Device]:
    """Scan a file or directory and return all detected devices."""
    devices: list[Device] = []

    if target.is_file():
        files = [target]
    elif target.is_dir():
        files = sorted(target.rglob("*"))
    else:
        print(f"Error: {target} not found", file=sys.stderr)
        return devices

    for f in files:
        if not f.is_file():
            continue
        band = EXTENSION_MAP.get(f.suffix.lower())
        if band is None:
            continue
        parser = PARSERS[band]
        try:
            devices.extend(parser(f))
        except Exception as e:
            print(f"Warning: failed to parse {f}: {e}", file=sys.stderr)

    return devices


# ---------------------------------------------------------------------------
# Output formatters
# ---------------------------------------------------------------------------

def print_table(devices: list[Device]) -> None:
    """Print a grouped text summary."""
    if not devices:
        print("No devices found.")
        return

    by_band: dict[str, list[Device]] = {}
    for d in devices:
        by_band.setdefault(d.band, []).append(d)

    band_order = [Band.SUBGHZ, Band.NFC, Band.RFID, Band.IR, Band.BLE]
    total = len(devices)

    print(f"\n{'='*60}")
    print(f"  Signal Mapper Report — {total} device(s) found")
    print(f"{'='*60}\n")

    for band in band_order:
        band_devices = by_band.get(band, [])
        if not band_devices:
            continue

        label = {
            Band.SUBGHZ: "SubGHz (300-928 MHz)",
            Band.NFC: "NFC (13.56 MHz)",
            Band.RFID: "RFID (125 kHz)",
            Band.IR: "Infrared",
            Band.BLE: "Bluetooth LE (2.4 GHz)",
        }[band]

        print(f"  [{label}] — {len(band_devices)} signal(s)")
        print(f"  {'-'*50}")

        for d in band_devices:
            proto = d.protocol if d.protocol != "Unknown" else "?"
            freq = d.frequency
            did = d.device_id or "(no ID)"
            src = Path(d.source_file).name
            line = f"    {proto:<20} {freq:<14} {did}"
            print(line)
            if d.signal_meta:
                meta_str = ", ".join(f"{k}={v}" for k, v in d.signal_meta.items())
                print(f"      meta: {meta_str}")
            print(f"      src:  {src}")
        print()

    print(f"{'='*60}\n")


def print_json(devices: list[Device]) -> None:
    """Print the catalog as JSON."""
    print(json.dumps([asdict(d) for d in devices], indent=2))


def print_stats(devices: list[Device]) -> None:
    """Print band-level stats."""
    if not devices:
        print("No devices found.")
        return

    by_band: dict[str, list[Device]] = {}
    for d in devices:
        by_band.setdefault(d.band, []).append(d)

    protocols: dict[str, set[str]] = {}
    for d in devices:
        protocols.setdefault(d.band, set()).add(d.protocol)

    print(f"\n  Band Stats ({len(devices)} total)")
    print(f"  {'Band':<25} {'Signals':>8}  {'Protocols':>10}")
    print(f"  {'-'*48}")
    for band in [Band.SUBGHZ, Band.NFC, Band.RFID, Band.IR, Band.BLE]:
        count = len(by_band.get(band, []))
        protos = len(protocols.get(band, set()))
        if count:
            print(f"  {band.value:<25} {count:>8}  {protos:>10}")
    print()


def generate_html(devices: list[Device], output_path: str) -> None:
    """Generate an HTML dashboard report."""
    by_band: dict[str, list[Device]] = {}
    for d in devices:
        by_band.setdefault(d.band, []).append(d)

    band_info = [
        (Band.SUBGHZ, "SubGHz (300-928 MHz)", "#e74c3c"),
        (Band.NFC, "NFC (13.56 MHz)", "#3498db"),
        (Band.RFID, "RFID (125 kHz)", "#2ecc71"),
        (Band.IR, "Infrared", "#9b59b6"),
        (Band.BLE, "Bluetooth LE (2.4 GHz)", "#f39c12"),
    ]

    html_parts = [
        '<!DOCTYPE html>',
        '<html><head><meta charset="utf-8">',
        '<title>Signal Mapper Report</title>',
        '<style>',
        'body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;',
        '  background: #0d1117; color: #c9d1d9; margin: 0; padding: 2rem; }',
        'h1 { color: #58a6ff; }',
        '.band { margin: 1.5rem 0; padding: 1rem; border-radius: 8px;',
        '  background: #161b22; border-left: 4px solid; }',
        '.band h2 { margin: 0 0 0.75rem 0; }',
        '.count { opacity: 0.6; font-size: 0.9em; }',
        'table { width: 100%; border-collapse: collapse; font-size: 0.9em; }',
        'th { text-align: left; padding: 0.4rem 0.6rem; border-bottom: 1px solid #30363d; color: #8b949e; }',
        'td { padding: 0.4rem 0.6rem; border-bottom: 1px solid #21262d; }',
        '.meta { color: #8b949e; font-size: 0.85em; }',
        '.stats { display: flex; gap: 1.5rem; margin: 1rem 0 2rem 0; }',
        '.stat-box { background: #161b22; padding: 1rem 1.5rem; border-radius: 8px; text-align: center; }',
        '.stat-num { font-size: 2rem; font-weight: bold; color: #58a6ff; }',
        '.stat-label { font-size: 0.85em; color: #8b949e; }',
        '</style></head><body>',
        '<h1>Signal Mapper Report</h1>',
        '<div class="stats">',
        f'<div class="stat-box"><div class="stat-num">{len(devices)}</div><div class="stat-label">Total Signals</div></div>',
    ]

    active_bands = sum(1 for b, _, _ in band_info if by_band.get(b))
    html_parts.append(f'<div class="stat-box"><div class="stat-num">{active_bands}</div><div class="stat-label">Active Bands</div></div>')
    protocols = set(d.protocol for d in devices if d.protocol != "Unknown")
    html_parts.append(f'<div class="stat-box"><div class="stat-num">{len(protocols)}</div><div class="stat-label">Protocols</div></div>')
    html_parts.append('</div>')

    for band, label, color in band_info:
        band_devices = by_band.get(band, [])
        if not band_devices:
            continue
        html_parts.append(f'<div class="band" style="border-color: {color};">')
        html_parts.append(f'<h2 style="color: {color};">{label} <span class="count">({len(band_devices)})</span></h2>')
        html_parts.append('<table><tr><th>Protocol</th><th>Frequency</th><th>Device ID</th><th>Metadata</th><th>Source</th></tr>')
        for d in band_devices:
            meta_str = ", ".join(f"{k}={v}" for k, v in d.signal_meta.items()) if d.signal_meta else ""
            src = Path(d.source_file).name
            html_parts.append(
                f'<tr><td>{d.protocol}</td><td>{d.frequency}</td>'
                f'<td>{d.device_id or "-"}</td>'
                f'<td class="meta">{meta_str}</td>'
                f'<td class="meta">{src}</td></tr>'
            )
        html_parts.append('</table></div>')

    html_parts.append('</body></html>')

    Path(output_path).write_text("\n".join(html_parts))
    print(f"HTML report written to {output_path}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Signal Mapper — multi-band Flipper Zero capture analyzer"
    )
    sub = parser.add_subparsers(dest="command")

    scan_p = sub.add_parser("scan", help="Scan captures and catalog devices")
    scan_p.add_argument("path", help="File or directory to scan")
    scan_p.add_argument("--json", action="store_true", help="Output as JSON")
    scan_p.add_argument("--html", metavar="FILE", help="Generate HTML dashboard")

    stats_p = sub.add_parser("stats", help="Show band-level statistics")
    stats_p.add_argument("path", help="File or directory to scan")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(1)

    target = Path(args.path)
    devices = scan_path(target)

    if args.command == "scan":
        if args.html:
            generate_html(devices, args.html)
        elif args.json:
            print_json(devices)
        else:
            print_table(devices)
    elif args.command == "stats":
        print_stats(devices)


if __name__ == "__main__":
    main()
