# signal-mapper

Multi-band wireless device scanner and mapper for Flipper Zero. Drop your Flipper capture files in and get a unified catalog of every device around you, organized by frequency band.

## Supported Bands

| Band | Flipper Format | Frequency | Example Devices |
|------|---------------|-----------|-----------------|
| SubGHz | `.sub` | 300-928 MHz | Garage doors, weather stations, car fobs, wireless sensors, doorbells |
| NFC | `.nfc` | 13.56 MHz | Transit cards, payment tags, smart posters, access badges |
| RFID | `.rfid` | 125 kHz | Access cards, pet microchips, key fobs |
| IR | `.ir` | Infrared | TV remotes, AC units, projectors, sound bars |
| BLE | `.ble` / serial log | 2.4 GHz | Fitness trackers, beacons, smart home, AirTags |

## How It Works

1. Use your Flipper Zero to scan and save captures across all bands.
2. Drop the capture files into `captures/` (organized by band or flat — the tool auto-detects).
3. Run the mapper to parse, catalog, and report.

## Usage

```bash
# Scan a directory of captures and print a summary
python3 tools/signal_mapper.py scan captures/

# Scan and output a structured JSON catalog
python3 tools/signal_mapper.py scan captures/ --json

# Scan and generate an HTML dashboard
python3 tools/signal_mapper.py scan captures/ --html report.html

# Scan a single file
python3 tools/signal_mapper.py scan captures/subghz/garage.sub

# Show stats by band
python3 tools/signal_mapper.py stats captures/
```

## Capture Directory

Organize however you like. The tool detects file types by extension:

```
captures/
  subghz/      # .sub files
  nfc/         # .nfc files
  rfid/        # .rfid files
  ir/          # .ir files
  ble/         # .ble or serial logs
```

Or just dump everything flat — the parser routes by extension.

## Output

The catalog tracks per device:
- Band and protocol
- Frequency (where applicable)
- Device identifier (UID, address, frequency signature)
- Protocol name if detected
- Signal metadata (modulation, data rate, bit count)
- First seen / last seen timestamps
- File source path
- Notes field for your own annotations

## Requirements

- Python 3.10+
- `pip install -r requirements.txt`
