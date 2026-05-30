# tinySA Project — Change Log

## 2026-04-26 — FastAPI REST API

### Added
- **`api.py`** — Full REST API (FastAPI/Uvicorn) for remote control of the tinySA via HTTP
  - Device management: `/device/connect`, `/device/disconnect`, `/device/commands`
  - Spectrum scanning: `/scan` (full sweep), `/measure` (spot frequency), `/measure/targets` (315 + 433.92 MHz)
  - Field survey: `/survey/waypoint`, `/survey/waypoints`, `/survey/export`
  - Raw command passthrough: `/command`
  - Screen capture as PNG: `/capture`
  - Thread-safe serial access with locking
  - CORS enabled for cross-origin access from any HTTP client
  - Auto-connects to tinySA on startup
  - Swagger UI docs at `/docs`
  - Runs on port 9502: `uvicorn api:app --host 0.0.0.0 --port 9502`

---

## 2026-04-25 — Field Survey & Bug Fixes

### Added
- **Field Survey tab** in Streamlit app (`streamlit_app.py`)
  - Spot measurement of 315 MHz and 433.92 MHz using narrow scan method
  - Waypoint marking with labels and optional GPS (browser geolocation or manual entry)
  - Signal strength bars with color-coded levels (strong/medium/weak)
  - Side-by-side grouped bar chart comparing both frequencies across waypoints
  - Signal map: OpenStreetMap plot with GPS coordinates, or bar chart for label-only waypoints
  - Summary stats: strongest, weakest, average per frequency
  - Export to JSON and CSV download buttons

### Fixed
- **`hop` command not supported** — firmware v1.4-175 returns `hop?`. Replaced with narrow `scan` (+/- 50kHz, 11 points) for spot measurements
- **Serial buffer corruption** — `data()` in `app.py` now skips non-numeric lines with try/except instead of crashing
- **`flush_serial()` improved** — now flushes twice with input buffer clear after each pass to prevent stale data leaking between survey and spectrum modes

---

## 2026-04-24 — Streamlit UI & Spectrum Visualization

### Added
- **`streamlit_app.py`** — Streamlit web UI with two tabs (Spectrum Analyzer + Field Survey)
  - Runs on port 9501: `streamlit run streamlit_app.py --server.port 9501`
  - Accessible on local network (bind `--server.address 0.0.0.0`)
- **Spectrum Analyzer tab**
  - Frequency presets: 315 MHz, 433.92 MHz, Both (wide)
  - Adjustable center, span, and scan points (101–451)
  - Plotly spectrum chart with:
    - Star markers on detected signals, diamonds for weak, X for none
    - Vertical lines at target frequencies (315 / 433.92 MHz)
    - Horizontal noise floor and detection threshold lines
    - Filled area under spectrum trace
  - Waterfall/spectrogram heatmap (builds up over successive scans)
    - Blue-to-red colorscale, target frequency markers
  - Detection cards: DETECTED / WEAK / No signal per target frequency
  - Metrics row: peak level, peak frequency, noise floor, timestamp
  - Detection event log with history
  - Auto-refresh mode with configurable interval
  - Raw data table (expandable)
- **Connection management UI**
  - Disconnect / Kill App buttons in sidebar
  - Connection Recovery panel on failure: Reconnect, Release Port & Reconnect, Kill App & Exit
  - Troubleshooting tips displayed on connection error

### Fixed
- **Firmware version polluting serial buffer** — moved version query to connection time, before any scans
- **Array length mismatch** — `do_scan()` truncates both arrays to the shorter length
- **Segmented scanning** — scans in 101-point segments matching `app.py`'s approach (device limit)

---

## 2026-04-24 — Connection Tester

### Added
- **`test_connection.py`** — 7-step connection diagnostic tool
  1. USB device detection (VID/PID scan, lists all COM ports if not found)
  2. Serial port open
  3. Command/response test (`info`)
  4. Firmware version query
  5. Temperature reading (not supported on this firmware)
  6. Frequency data fetch
  7. Sweep data read with min/max dBm

### Results
- 6/7 tests passed on first run
- Temperature (`k` command) not supported by firmware v1.4-175

---

## 2026-04-24 — Standalone Field Survey CLI

### Added
- **`field_survey.py`** — CLI tool for walking surveys (standalone, no web UI)
  - Continuous polling of 315 MHz and 433.92 MHz
  - Live ASCII signal meter in terminal
  - Waypoint marking with grid labels or GPS coordinates
  - Exports `survey_data.json` with full time-series
  - Generates `heatmap_*.png` files (matplotlib)
  - Pause/resume, keyboard controls

---

## Pre-existing — Original Library

### `app.py` — tinySA Python library (3rd party)
- Serial communication with tinySA (VID=0x0483, PID=0x5740)
- Auto-detect COM port
- Commands: scan, sweep, data, frequencies, capture, markers, RBW, output control
- CLI with argparse: `--scan`, `--plot`, `--capture`, `--save` (CSV)

### Modified
- `data()` method: added try/except to skip non-numeric lines (prevents crash on corrupted serial data)

---

## Device Info

| Field | Value |
|-------|-------|
| Model | tinySA |
| Firmware | tinySA_v1.4-175-g1419a93 |
| Build | Jul 2 2024 |
| MCU | STM32F072xB (ARM Cortex-M0) |
| USB | VID=0x0483 PID=0x5740 |
| Port | COM5 |
| Unsupported commands | `hop`, `k` (temperature), `scanraw` (binary, not text-safe) |

## Architecture

```
tinysa/
├── app.py               # Core tinySA serial library (modified)
├── api.py               # FastAPI REST API (port 9502)
├── streamlit_app.py     # Streamlit web UI (port 9501)
├── test_connection.py   # Connection diagnostic tool
├── field_survey.py      # CLI field survey tool
└── CHANGELOG.md         # This file
```
