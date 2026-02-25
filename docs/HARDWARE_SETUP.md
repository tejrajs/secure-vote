# SecureVote — Hardware Setup Guide

**Audience: Booth Technicians setting up Raspberry Pi devices**

---

## Table of Contents

1. [Bill of Materials](#1-bill-of-materials)
2. [Raspberry Pi Base Setup](#2-raspberry-pi-base-setup)
3. [Fingerprint Sensor (AS608)](#3-fingerprint-sensor-as608)
4. [NFC Card Reader (MFRC522)](#4-nfc-card-reader-mfrc522)
5. [Thermal Receipt Printer](#5-thermal-receipt-printer)
6. [TFT Status Display (ST7735)](#6-tft-status-display-st7735)
7. [Status LEDs (WS2812B / Simple LEDs)](#7-status-leds-ws2812b--simple-leds)
8. [UPS / Battery Backup](#8-ups--battery-backup)
9. [Wiring Diagram Summary](#9-wiring-diagram-summary)
10. [Testing Hardware Modules](#10-testing-hardware-modules)
11. [Enabling Hardware in Config](#11-enabling-hardware-in-config)
12. [Troubleshooting Hardware](#12-troubleshooting-hardware)

---

## 1. Bill of Materials

### Per Voting Machine (Raspberry Pi terminal)

| Component | Model | Qty | Notes |
|---|---|---|---|
| SBC | Raspberry Pi 4 Model B (4GB) | 1 | Or Pi 400 |
| Storage | microSD 32GB Class 10 | 1 | Or USB SSD |
| Touchscreen | Official 7" DSI touchscreen | 1 | Or HDMI + USB touch |
| Fingerprint sensor | AS608 / R307 module | 1 | 3.3V UART |
| NFC reader | MFRC522 | 1 | SPI interface |
| Thermal printer | Adafruit Mini Thermal | 1 | UART, 5V–9V |
| Status LEDs | WS2812B strip (5 LEDs) or 5× simple LEDs | 1 | |
| TFT display | 1.8" ST7735 (160×128) | 1 | SPI |
| UPS HAT | Waveshare UPS HAT (B) | 1 | 18650 cells |
| Case | Aluminium enclosure | 1 | Tamper-evident seals |
| Power | 5V/3A USB-C adapter | 1 | |

### Per Local Server (NUC / Pi)

| Component | Model | Qty |
|---|---|---|
| Mini PC | Intel NUC or Raspberry Pi 4 (8GB) | 1 |
| Storage | 128GB SSD | 1 |
| UPS | APC Back-UPS 600VA | 1 |
| Network | Gigabit switch (unmanaged) | 1 |
| Status LEDs | Same as voting machine | 1 |
| TFT display | Same as voting machine (optional) | 1 |

---

## 2. Raspberry Pi Base Setup

### 2.1 Operating System

Flash **Raspberry Pi OS Lite (64-bit)** — no desktop required for server role. For voting machines with a touchscreen, use Raspberry Pi OS with Desktop.

```bash
# After flashing, enable SSH
touch /boot/ssh

# Set hostname per device
sudo raspi-config
# → System Options → Hostname → e.g., "booth1-machine1"
```

### 2.2 System Updates

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3 python3-pip git libopenjp2-7 libtiff5
```

### 2.3 Enable Required Interfaces

```bash
sudo raspi-config
# → Interface Options:
#   ✅ SPI (for MFRC522, TFT display)
#   ✅ Serial Port (for fingerprint, thermal printer)
#       - Hardware serial: YES
#       - Serial console: NO
#   ✅ I2C (for UPS HAT)
```

Reboot after enabling interfaces.

### 2.4 Install Python Dependencies

```bash
cd /opt/securevote
pip3 install -r requirements.txt

# Hardware-specific libraries (Raspberry Pi only)
pip3 install RPi.GPIO mfrc522 pyfingerprint spidev
```

### 2.5 Clone the Repository

```bash
sudo mkdir -p /opt/securevote
sudo chown pi:pi /opt/securevote
git clone https://github.com/your-org/securevote.git /opt/securevote
cd /opt/securevote
```

### 2.6 Create systemd Services

**Local server service** (`/etc/systemd/system/securevote-local.service`):

```ini
[Unit]
Description=SecureVote Local Booth Server
After=network.target

[Service]
Type=simple
User=pi
WorkingDirectory=/opt/securevote
ExecStart=/usr/bin/python3 local_server/local_node.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

**Voting machine service** (`/etc/systemd/system/securevote-machine.service`):

```ini
[Unit]
Description=SecureVote Voting Machine
After=network.target securevote-local.service

[Service]
Type=simple
User=pi
WorkingDirectory=/opt/securevote
Environment=MACHINE_ID=MACHINE_1A
ExecStart=/usr/bin/python3 voting_machine/voting_app.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable securevote-local
sudo systemctl enable securevote-machine
sudo systemctl start securevote-local
```

---

## 3. Fingerprint Sensor (AS608)

### 3.1 Wiring

The AS608 uses UART at 3.3V logic levels.

| AS608 Pin | Raspberry Pi Pin | GPIO |
|---|---|---|
| VCC | Pin 1 (3.3V) | — |
| GND | Pin 6 (GND) | — |
| TX | Pin 10 (RXD) | GPIO15 |
| RX | Pin 8 (TXD) | GPIO14 |
| WAKEUP | Not connected | — |

> **Important:** The AS608 runs at 3.3V. Do **not** connect to 5V pins.

### 3.2 Verify UART

```bash
# Check serial port is available
ls /dev/ttyAMA0  # or /dev/serial0

# Quick connectivity test
python3 -c "
import serial
s = serial.Serial('/dev/ttyAMA0', 57600, timeout=1)
print('Serial open:', s.isOpen())
s.close()
"
```

### 3.3 Install pyfingerprint

```bash
pip3 install pyfingerprint
```

Test the sensor:

```python
from pyfingerprint.pyfingerprint import PyFingerprint

f = PyFingerprint('/dev/ttyAMA0', 57600, 0xFFFFFFFF, 0x00000000)
if f.verifyPassword():
    print("Fingerprint sensor connected!")
    print(f"Stored templates: {f.getTemplateCount()}")
else:
    print("Password incorrect")
```

### 3.4 Enable in Config

```python
HARDWARE = {
    'fingerprint_enabled': True,
    ...
}
```

---

## 4. NFC Card Reader (MFRC522)

### 4.1 Wiring (SPI)

| MFRC522 Pin | Raspberry Pi Pin | GPIO |
|---|---|---|
| SDA (CS) | Pin 24 | GPIO8 (CE0) |
| SCK | Pin 23 | GPIO11 (SCLK) |
| MOSI | Pin 19 | GPIO10 |
| MISO | Pin 21 | GPIO9 |
| GND | Pin 25 | — |
| RST | Pin 22 | GPIO25 |
| 3.3V | Pin 17 | — |

### 4.2 Install mfrc522

```bash
pip3 install mfrc522 spidev
```

Test the reader:

```python
import mfrc522
reader = mfrc522.SimpleMFRC522()
print("Scan a card...")
uid, text = reader.read()
print(f"UID: {uid}")
```

### 4.3 Voter Card Format

NFC voter cards should be pre-programmed with the voter's ID (or left blank — the UID alone identifies the card). The `VoterCardReader.read_card()` method returns:

```python
{
    "detected": True,
    "card_uid": "1234567890",      # Numeric UID
    "card_hash": "sha256hexstring" # For officer lookup
}
```

### 4.4 Enable in Config

```python
HARDWARE = {
    'nfc_enabled': True,
    ...
}
```

---

## 5. Thermal Receipt Printer

### 5.1 Wiring (UART)

The mini thermal printer uses UART at 5V–9V power and 3.3V logic.

| Printer Wire | Connection |
|---|---|
| Green (TX) | GPIO27 (RX from Pi — use level shifter!) |
| Yellow (RX) | GPIO17 (TX from Pi) |
| Black (GND) | GND |
| Red (VCC) | 5V–9V external supply |

> **Warning:** Use a logic level shifter (3.3V ↔ 5V) for the TX/RX lines if the printer uses 5V logic. The Pi GPIO is 3.3V only.

### 5.2 Power Supply

The thermal printer requires a **separate 5V–9V power supply** capable of at least 1.5A (peak draw during printing). Do not power from the Pi's 5V rail.

### 5.3 Configure Serial Port

```bash
# Verify serial port is available
ls /dev/ttyS0  # or /dev/serial0

# Set baud rate to 19200 (Adafruit mini printer default)
stty -F /dev/ttyS0 19200
```

### 5.4 Test Printing

```python
from voting_machine.receipt_printer import ReceiptPrinter
printer = ReceiptPrinter(enabled=True)
printer.print_receipt(
    receipt="A3F8B2C1-D4E5F6A7",
    candidate="Alice Johnson",
    booth="BOOTH_1",
    timestamp="2024-03-10 09:15:22"
)
```

### 5.5 Enable in Config

```python
HARDWARE = {
    'printer_enabled': True,
    ...
}
```

---

## 6. TFT Status Display (ST7735)

### 6.1 Wiring (SPI1)

Use SPI1 (separate from MFRC522 on SPI0) to avoid bus conflicts.

| ST7735 Pin | Raspberry Pi Pin | GPIO |
|---|---|---|
| VCC | Pin 1 (3.3V) | — |
| GND | Pin 9 (GND) | — |
| CS | Pin 26 | GPIO7 (CE1) |
| RESET | Pin 11 | GPIO17 |
| A0/DC | Pin 22 | GPIO25 |
| SDA (MOSI) | Pin 38 | GPIO20 (SPI1 MOSI) |
| SCL (SCK) | Pin 40 | GPIO21 (SPI1 SCLK) |

Enable SPI1 in `/boot/config.txt`:

```
dtoverlay=spi1-3cs
```

### 6.2 Install Display Libraries

```bash
pip3 install adafruit-circuitpython-st7735r adafruit-circuitpython-display-text Pillow
```

### 6.3 Test Display

```python
from local_server.status_display import ServerStatusDisplay
display = ServerStatusDisplay(enabled=True)
display.update({
    "booth_id": "BOOTH_1",
    "total_votes": 42,
    "chain_len": 9,
    "pending": 2,
    "online": True,
    "valid": True,
})
```

### 6.4 Enable in Config

```python
HARDWARE = {
    'tft_enabled': True,
    ...
}
```

---

## 7. Status LEDs (WS2812B / Simple LEDs)

### 7.1 Option A — Simple GPIO LEDs

Wire 5 standard LEDs (with 330Ω resistors) to BCM GPIO pins:

| LED | BCM GPIO | Pi Pin |
|---|---|---|
| server_online | 17 | Pin 11 |
| chain_valid | 27 | Pin 13 |
| central_sync | 22 | Pin 15 |
| vote_in_progress | 23 | Pin 16 |
| error | 24 | Pin 18 |

### 7.2 Option B — WS2812B LED Strip

For addressable RGB LEDs, use a 5-LED WS2812B strip on GPIO18 (PWM):

```bash
pip3 install rpi-ws281x
```

Modify `local_server/status_leds.py` to use the `rpi_ws281x` library for colour control.

### 7.3 Enable in Config

```python
HARDWARE = {
    'leds_enabled': True,
    ...
}
```

---

## 8. UPS / Battery Backup

### Waveshare UPS HAT

1. Stack the UPS HAT onto the Raspberry Pi GPIO header
2. Insert two 18650 Li-ion cells (fully charged)
3. Enable I2C to read battery state:

```bash
sudo apt install -y i2c-tools
i2cdetect -y 1  # Should show device at 0x36 (MAX17040)
```

Read battery percentage:

```python
import smbus2

bus = smbus2.SMBus(1)
# MAX17040 register 0x04 = SOC (State of Charge)
data = bus.read_i2c_block_data(0x36, 0x04, 2)
soc = (data[0] << 8 | data[1]) >> 8
print(f"Battery: {soc}%")
```

### APC UPS (for Local Server)

```bash
sudo apt install -y apcupsd
# Configure /etc/apcupsd/apcupsd.conf
# Set UPSTYPE=usb
sudo systemctl enable apcupsd
```

---

## 9. Wiring Diagram Summary

```
Raspberry Pi 4
│
├── UART0 (/dev/ttyAMA0)
│   └── AS608 Fingerprint sensor (TX↔RX, 3.3V)
│
├── UART? (/dev/ttyS0)
│   └── Thermal printer (via level shifter, external 5V PSU)
│
├── SPI0 (GPIO8/9/10/11)
│   └── MFRC522 NFC Reader (RST on GPIO25)
│
├── SPI1 (GPIO20/21)
│   └── ST7735 TFT Display (CS=GPIO7, DC=GPIO25, RST=GPIO17)
│       ⚠ Use different CS and RST than MFRC522!
│
├── GPIO17 — LED: server_online
├── GPIO27 — LED: chain_valid
├── GPIO22 — LED: central_sync
├── GPIO23 — LED: vote_in_progress
├── GPIO24 — LED: error
│
├── DSI — Official 7" Touchscreen
│
└── I2C — UPS HAT (Waveshare)
```

> **Pin conflict note:** GPIO17 is used for `server_online` LED AND UART TX for the thermal printer in some configurations. If both are needed simultaneously, move the LED to GPIO5 and update `status_leds.py → PINS`.

---

## 10. Testing Hardware Modules

Run each module's mock mode first (no hardware), then with hardware enabled:

```bash
# Test fingerprint (mock)
python3 -c "
from voting_machine.fingerprint import FingerprintAuth
f = FingerprintAuth(enabled=False)
print(f.verify_voter())
"

# Test NFC (mock)
python3 -c "
from voting_machine.card_reader import VoterCardReader
r = VoterCardReader(enabled=False)
print(r.read_card(timeout_seconds=1))
"

# Test printer (mock — prints to console)
python3 -c "
from voting_machine.receipt_printer import ReceiptPrinter
p = ReceiptPrinter(enabled=False)
p.print_receipt('A3F8-B2C1', 'Alice', 'BOOTH_1', '2024-03-10')
"

# Test LEDs (mock)
python3 -c "
from local_server.status_leds import StatusLEDs
leds = StatusLEDs(enabled=False)
leds.startup_sequence()
leds.set('server_online', True)
"
```

---

## 11. Enabling Hardware in Config

Edit `config.py` on each Raspberry Pi device:

```python
HARDWARE = {
    'fingerprint_enabled': True,   # AS608 connected on /dev/ttyAMA0
    'nfc_enabled':         True,   # MFRC522 on SPI0
    'printer_enabled':     True,   # Thermal printer on /dev/ttyS0
    'leds_enabled':        True,   # Simple LEDs on GPIO
    'tft_enabled':         True,   # ST7735 on SPI1
}
```

Each module gracefully falls back to mock/console mode if the hardware is not found, so setting `True` when hardware is absent will just log a warning.

---

## 12. Troubleshooting Hardware

### Fingerprint sensor not detected

```bash
# Check serial is enabled
ls /dev/serial0 /dev/ttyAMA0
# If missing: sudo raspi-config → Interface Options → Serial Port

# Check baud rate
python3 -c "
import serial
s = serial.Serial('/dev/ttyAMA0', 57600, timeout=2)
s.write(b'\xEF\x01\xFF\xFF\xFF\xFF\x01\x00\x03\x01\x00\x05')
print(s.read(12).hex())
"
# Expected: EF01FFFFFFFF07000300000A
```

### MFRC522 not reading cards

```bash
# Verify SPI is enabled
lsmod | grep spi_bcm2835

# Check wiring: SDA (CS) → GPIO8, RST → GPIO25
python3 -c "import RPi.GPIO as GPIO; GPIO.setmode(GPIO.BCM); GPIO.setup(25, GPIO.OUT); GPIO.output(25, 1)"
```

### Thermal printer not printing

```bash
# Test serial write directly
python3 -c "
import serial
s = serial.Serial('/dev/ttyS0', 19200)
s.write(b'Hello Printer\n')
s.close()
"
# If nothing prints: check power supply (printer needs external PSU)
```

### TFT display blank

```bash
# Verify SPI1 enabled
dtoverlay=spi1-3cs  # must be in /boot/config.txt

# Check with a simple test
python3 -c "
import board, busio, digitalio
from adafruit_st7735r import ST7735R
spi = busio.SPI(clock=board.SCLK_1, MOSI=board.MOSI_1)
print('SPI initialized')
"
```

### LEDs not lighting

```bash
# Test GPIO directly
python3 -c "
import RPi.GPIO as GPIO, time
GPIO.setmode(GPIO.BCM)
GPIO.setup(17, GPIO.OUT)
GPIO.output(17, GPIO.HIGH)
time.sleep(1)
GPIO.output(17, GPIO.LOW)
GPIO.cleanup()
print('GPIO test complete')
"
```
