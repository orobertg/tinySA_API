# tinySA API & Field Survey Tools

Python tools for controlling and monitoring a [tinySA Spectrum Analyzer](https://www.tinysa.org/) over USB — including a REST API, a Streamlit web UI, and a CLI field survey tool.

## Features

- **REST API** (`tinysa/api.py`) — FastAPI service exposing spectrum scanning, spot measurements, field survey waypoints, and raw command passthrough over HTTP
- **Streamlit UI** (`tinysa/ui.py`) — Web interface with a live spectrum analyzer, waterfall spectrogram, and guided field survey mode
- **CLI Field Survey** (`tinysa/survey.py`) — Terminal tool for walking surveys: continuous level monitoring, waypoint marking, and heatmap export
- **Connection Tester** (`tools/test_connection.py`) — 7-step USB/serial diagnostic

---

## Hardware Requirements

- [tinySA Spectrum Analyzer](https://www.tinysa.org/) connected via USB
  - USB VID: `0x0483` / PID: `0x5740`
  - Firmware tested: `tinySA_v1.4-175`
- USB Micro-B to USB-A (or USB-C) cable

---

## Software Requirements

- Python **3.8** or higher
- Linux or Windows (macOS should work but is untested)

Install all Python dependencies:

```bash
pip install -r requirements.txt
```

---

## Platform Setup

### Linux — Serial Port Permissions

On Linux, your user must be in the `dialout` group to access the serial port without `sudo`:

```bash
bash scripts/linux/setup_serial_permissions.sh
```

Log out and back in, or run `newgrp dialout` in the current shell for the change to take effect.

> **Verify:** `groups $USER` should include `dialout`

### Windows — USB Driver

The tinySA enumerates as an STM32 Virtual COM Port. If it does not appear in Device Manager, install the [STM32 Virtual COM Port driver](https://www.st.com/en/development-tools/stsw-stm32102.html). On Windows 10/11 it is usually detected automatically.

---

## Usage

### 1. Streamlit Web UI

The browser-based UI runs on port **9501** with two tabs: **Spectrum Analyzer** and **Field Survey**.

**Linux:**
```bash
bash scripts/linux/start_ui.sh
```

**Windows:**
```powershell
.\scripts\windows\start_ui.ps1
```

Open `http://localhost:9501` in a browser. To expose on your local network use `--server.address 0.0.0.0` (already set in the scripts).

#### Spectrum Analyzer tab
- Frequency presets (315 MHz / 433.92 MHz / Wide)
- Adjustable center, span, and scan point count
- Plotly spectrum chart with noise floor, detection threshold, and signal markers
- Waterfall spectrogram (builds up across successive scans)
- Detection log with SNR-based classification (DETECTED / WEAK / None)
- Auto-refresh mode

#### Field Survey tab
- Spot measurement of 315 MHz and 433.92 MHz
- Waypoint marking with custom labels
- Optional GPS location (browser geolocation or manual lat/lon entry)
- Signal strength comparison chart across waypoints
- OpenStreetMap signal map (when GPS coordinates are available)
- Export survey data as JSON or CSV

---

### 2. REST API

The API runs on port **9502**. It auto-connects to the tinySA on startup. Interactive Swagger docs are at `http://localhost:9502/docs`.

**Linux:**
```bash
bash scripts/linux/start_api.sh
# stop:
bash scripts/linux/stop_api.sh
```

**Windows:**
```powershell
.\scripts\windows\start_api.ps1
# stop:
.\scripts\windows\stop_api.ps1
```

#### Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/` | API info and connection status |
| GET | `/device` | Device connection status and firmware version |
| POST | `/device/connect` | Connect to tinySA (auto-detects COM port) |
| POST | `/device/disconnect` | Disconnect from tinySA |
| GET | `/device/commands` | List all supported firmware commands |
| GET | `/scan` | Full spectrum scan — returns frequencies + amplitudes as JSON |
| GET | `/measure` | Spot measurement at a specific frequency |
| GET | `/measure/targets` | Measure 315 MHz and 433.92 MHz simultaneously |
| POST | `/sweep` | Set sweep start/stop frequency |
| GET | `/frequencies` | Get current frequency list from device |
| GET | `/data/{channel}` | Raw amplitude data for channel 0 or 1 |
| POST | `/survey/waypoint` | Mark a waypoint and record measurements |
| GET | `/survey/waypoints` | List all waypoints with summary stats |
| DELETE | `/survey/waypoints` | Clear all waypoints |
| GET | `/survey/export` | Export full survey as JSON |
| POST | `/command` | Send a raw command to the device |
| GET | `/capture` | Capture tinySA screen and return as PNG |

**Query parameters for `/scan`:**

| Parameter | Default | Description |
|-----------|---------|-------------|
| `center_mhz` | `374.46` | Center frequency in MHz |
| `span_mhz` | `130.0` | Span in MHz |
| `points` | `451` | Number of scan points (max ~900 in segments of 101) |

**Examples:**

```bash
# Scan 315 MHz ± 5 MHz
curl "http://localhost:9502/scan?center_mhz=315&span_mhz=10&points=101"

# Spot measurement at 433.92 MHz
curl "http://localhost:9502/measure?frequency_mhz=433.92&bandwidth_khz=50"

# Measure both target frequencies
curl "http://localhost:9502/measure/targets"

# Send a raw command
curl -X POST http://localhost:9502/command \
     -H "Content-Type: application/json" \
     -d '{"command": "rbw auto"}'
```

---

### 3. CLI Field Survey

Terminal tool for walking surveys. Continuously monitors 315 MHz and 433.92 MHz with a live ASCII signal meter. Mark waypoints as you move, then get a heatmap report on exit.

```bash
python -m tinysa.survey
```

**Controls:**

| Key | Action |
|-----|--------|
| `w` or Enter | Mark waypoint (prompts for label) |
| `g` | Mark waypoint with GPS coordinates (lat, lon) |
| `p` | Pause / resume measurements |
| `q` | Stop survey and generate report |

Outputs on exit:
- `survey_data.json` — full time-series + waypoints
- `heatmap_315_MHz.png` / `heatmap_433p92_MHz.png` — signal strength charts (requires matplotlib)

---

### 4. Connection Tester

Runs 7 diagnostic checks against the connected tinySA:

1. USB device detection (by VID/PID)
2. Serial port open
3. Command/response (`info`)
4. Firmware version query
5. Temperature reading
6. Frequency data fetch
7. Sweep data read

```bash
python tools/test_connection.py
```

Or via the helper scripts:

```bash
bash scripts/linux/test_serial.sh     # Linux
.\scripts\windows\test_serial.ps1    # Windows
```

---

## Running as a Service

For production or headless use, install the REST API as a background service that starts automatically on boot.

### Windows — NSSM (Non-Sucking Service Manager)

**Prerequisites:**
1. Install NSSM — pick one:
   ```powershell
   winget install NSSM.NSSM
   # or
   choco install nssm
   ```
   Or download from [nssm.cc/download](https://nssm.cc/download) and add `nssm.exe` to your PATH.

2. Create and populate the Python virtual environment:
   ```powershell
   python -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   ```

**Install the service (run PowerShell as Administrator):**
```powershell
.\scripts\windows\install_service.ps1
# Custom port:
.\scripts\windows\install_service.ps1 -Port 8080
# Custom service name:
.\scripts\windows\install_service.ps1 -ServiceName MyTinySA -Port 9502
```

The script auto-detects the `.venv` uvicorn, configures daily log rotation, sets the service to auto-start, and starts it immediately.

**Manage the service:**
```powershell
nssm status  tinySA-API
nssm stop    tinySA-API
nssm start   tinySA-API
nssm restart tinySA-API
nssm edit    tinySA-API    # opens GUI editor
```

**Uninstall:**
```powershell
.\scripts\windows\uninstall_service.ps1
```

---

### Linux — systemd

The setup script handles everything in one pass: venv creation, dependency install, serial port permissions, and systemd service registration.

```bash
sudo bash scripts/linux/setup.sh          # default port 9502
sudo bash scripts/linux/setup.sh 8080     # custom port
```

**Steps performed:**
1. Checks Python 3.8+
2. Creates `.venv` and installs `requirements.txt`
3. Adds the current user to the `dialout` group
4. Creates `logs/` directory
5. Writes `/etc/systemd/system/tinysa-api.service` and starts it

The systemd unit includes `SupplementaryGroups=dialout` so serial port access works without a logout/login cycle.

**Manage the service:**
```bash
sudo systemctl status  tinysa-api
sudo systemctl stop    tinysa-api
sudo systemctl start   tinysa-api
sudo systemctl restart tinysa-api
journalctl -u tinysa-api -f        # follow live logs
```

**Uninstall:**
```bash
sudo bash scripts/linux/uninstall_service.sh
```

---

## Testing the API

Start the API first, then run the test suite:

```bash
# Linux
bash scripts/linux/start_api.sh &
bash scripts/linux/test_api.sh

# With a remote host
bash scripts/linux/test_api.sh http://192.168.1.10:9502
```

```powershell
# Windows
.\scripts\windows\start_api.ps1     # in one terminal
.\scripts\windows\test_api.ps1      # in another

# With a remote host
.\scripts\windows\test_api.ps1 -BaseUrl http://192.168.1.10:9502
```

The test suite covers all major endpoint groups and reports pass/fail per test with a final summary.

---

## Project Structure

```
tinysa/
├── tinysa/                 # Python package
│   ├── __init__.py
│   ├── device.py           # Core tinySA serial driver (derived from erikkaashoek/tinySA)
│   ├── presets.py          # Preset persistence (scan configs + monitored frequencies)
│   ├── api.py              # FastAPI REST API  (port 9502)
│   ├── ui.py               # Streamlit web UI  (port 9501)
│   └── survey.py           # CLI walking survey tool
├── tools/
│   └── test_connection.py  # Serial connection diagnostic
├── tests/                  # Unit tests
├── scripts/
│   ├── linux/
│   │   ├── setup.sh                     Full setup + systemd service install
│   │   ├── uninstall_service.sh         Remove systemd service
│   │   ├── start_api.sh                 Start REST API (manual / dev)
│   │   ├── stop_api.sh                  Stop REST API (manual / dev)
│   │   ├── start_ui.sh                  Start Streamlit UI
│   │   ├── test_api.sh                  Test all API endpoints
│   │   ├── test_serial.sh               Run serial connection diagnostic
│   │   └── setup_serial_permissions.sh  Add user to dialout group only
│   └── windows/
│       ├── install_service.ps1          Install API as NSSM Windows service
│       ├── uninstall_service.ps1        Remove NSSM service
│       ├── start_api.ps1                Start REST API (manual / dev)
│       ├── stop_api.ps1                 Stop REST API (manual / dev)
│       ├── start_ui.ps1                 Start Streamlit UI
│       ├── test_api.ps1                 Test all API endpoints
│       └── test_serial.ps1              Run serial connection diagnostic
├── pyproject.toml          # Package metadata and build config
├── requirements.txt        # Python dependencies
├── LICENSE
└── CHANGELOG.md
```

---

## Troubleshooting

**Device not detected**
- Linux: run `lsusb | grep 0483` — if nothing appears the USB cable or device is the issue
- Windows: check Device Manager for "STM32 Virtual COM Port" under Ports (COM & LPT)
- Run `python tools/test_connection.py` for a detailed diagnostic with a list of all detected COM ports

**Serial port busy / Permission denied**
- Close other apps using the port (tinySA desktop app, PuTTY, serial monitors)
- Windows: `.\scripts\windows\stop_api.ps1` kills a stale API process
- Linux: `lsof /dev/ttyACM0` shows what has the port open

**Scan returns no data**
- Disconnect and reconnect the USB cable to clear the device serial buffer
- Run `python tools/test_connection.py` to confirm the link is clean before starting the API

**`hop` command not supported**
- Firmware `v1.4-175` does not implement `hop`. Spot measurements use a narrow `scan` (±50 kHz, 11 points) automatically — no action needed.

**Streamlit / API conflict on the same port**
- API uses port **9502**, UI uses **9501** — they do not conflict and can run simultaneously.

---

## License

MIT License. See [LICENSE](LICENSE) for details.

`tinysa/device.py` is derived from the [tinySA Python library](https://github.com/erikkaashoek/tinySA) by Erik Kaashoek, MIT License.
