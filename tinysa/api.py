#!/usr/bin/env python3
"""
tinySA REST API — FastAPI service for remote spectrum analyzer control.

REST API for remote control of the tinySA Spectrum Analyzer over HTTP.

Usage:
    uvicorn tinysa.api:app --host 0.0.0.0 --port 9502 --reload

Endpoints:
    GET  /                        — API info and status
    GET  /device                  — Device info and connection status
    POST /device/connect          — Connect to tinySA
    POST /device/disconnect       — Disconnect from tinySA
    GET  /device/commands         — List supported firmware commands

    GET  /scan                    — Full spectrum scan
    GET  /measure                 — Spot measurement at specific frequency
    GET  /measure/targets         — Measure 315 MHz + 433.92 MHz

    POST /sweep                   — Configure sweep parameters
    GET  /frequencies             — Get current frequency list
    GET  /data/{channel}          — Raw data from channel 0 or 1

    POST /survey/waypoint         — Mark a survey waypoint with measurement
    GET  /survey/waypoints        — List all waypoints
    DELETE /survey/waypoints      — Clear all waypoints
    GET  /survey/export           — Export survey data as JSON

    POST /command                 — Send raw command to device
    GET  /capture                 — Capture screen as PNG image
"""

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from typing import Optional
import numpy as np
import threading
import time
import io
from datetime import datetime
from tinysa.device import tinySA, getport
from tinysa.presets import load_presets, save_presets

# =====================================================================
# App setup
# =====================================================================

app = FastAPI(
    title="tinySA API",
    description="REST API for controlling a tinySA Spectrum Analyzer via HTTP.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# =====================================================================
# Device state (singleton with thread lock)
# =====================================================================

class DeviceState:
    def __init__(self):
        self.sa: Optional[tinySA] = None
        self.lock = threading.Lock()
        self.device_info: str = ""
        self.port: str = ""
        self.connected: bool = False
        self.survey_waypoints: list = []
        self.survey_readings: list = []
        self.scan_presets, self.targets = load_presets()

    def require_connection(self):
        if not self.connected or self.sa is None:
            raise HTTPException(status_code=503, detail="tinySA not connected. POST /device/connect first.")

    def flush(self):
        """Drain stale serial data."""
        if self.sa and self.sa.serial:
            self.sa.serial.reset_input_buffer()
            for _ in range(2):
                self.sa.serial.write(b"\r")
                self.sa.fetch_data()
                self.sa.serial.reset_input_buffer()


device = DeviceState()

# =====================================================================
# Request/Response models
# =====================================================================

class ConnectRequest(BaseModel):
    port: Optional[str] = Field(None, description="COM port (auto-detect if omitted)")

class SweepRequest(BaseModel):
    start_hz: float = Field(..., description="Start frequency in Hz")
    stop_hz: float = Field(..., description="Stop frequency in Hz")

class WaypointRequest(BaseModel):
    label: str = Field(..., description="Waypoint name/label")
    lat: Optional[float] = Field(None, description="Latitude")
    lon: Optional[float] = Field(None, description="Longitude")
    gps_accuracy: Optional[float] = Field(None, description="GPS accuracy in meters")

class CommandRequest(BaseModel):
    command: str = Field(..., description="Raw command to send to tinySA")

class MeasureRequest(BaseModel):
    frequency_hz: float = Field(..., description="Center frequency in Hz")
    bandwidth_hz: float = Field(50000, description="Measurement bandwidth +/- Hz")

class TargetRequest(BaseModel):
    label: str = Field(..., description="Display label for this frequency")
    frequency_hz: float = Field(..., description="Frequency in Hz")

class PresetRequest(BaseModel):
    name: str = Field(..., description="Preset name")
    center_mhz: float = Field(..., description="Center frequency in MHz")
    span_mhz: float = Field(..., description="Span in MHz")

# =====================================================================
# Root / Info
# =====================================================================

@app.get("/", tags=["Info"])
def root():
    return {
        "service": "tinySA API",
        "version": "1.0.0",
        "connected": device.connected,
        "port": device.port,
        "firmware": device.device_info,
        "endpoints": {
            "device": "/device",
            "scan": "/scan",
            "measure": "/measure",
            "measure_targets": "/measure/targets",
            "survey": "/survey/waypoints",
            "targets": "/targets",
            "presets": "/presets",
            "capture": "/capture",
            "docs": "/docs",
        },
    }

# =====================================================================
# Device management
# =====================================================================

@app.get("/device", tags=["Device"])
def device_status():
    return {
        "connected": device.connected,
        "port": device.port,
        "firmware": device.device_info,
    }


@app.post("/device/connect", tags=["Device"])
def device_connect(req: ConnectRequest = ConnectRequest()):
    with device.lock:
        if device.connected and device.sa:
            return {"status": "already_connected", "port": device.port, "firmware": device.device_info}

        try:
            port = req.port or getport()
            sa = tinySA(port)
            sa.open()
            info = sa.cmd("version").strip().split('\n')[0].strip()

            device.sa = sa
            device.port = port
            device.device_info = info
            device.connected = True

            return {"status": "connected", "port": port, "firmware": info}
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Connection failed: {str(e)}")


@app.post("/device/disconnect", tags=["Device"])
def device_disconnect():
    with device.lock:
        if device.sa:
            try:
                device.sa.close()
            except Exception:
                pass
        device.sa = None
        device.connected = False
        device.port = ""
        device.device_info = ""
        return {"status": "disconnected"}


@app.get("/device/commands", tags=["Device"])
def device_commands():
    device.require_connection()
    with device.lock:
        device.flush()
        data = device.sa.cmd("help")
        commands = data.replace("commands:", "").strip().split()
        return {"commands": commands, "count": len(commands)}

# =====================================================================
# Spectrum scan
# =====================================================================

@app.get("/scan", tags=["Spectrum"])
def scan(
    center_mhz: float = Query(374.46, description="Center frequency in MHz"),
    span_mhz: float = Query(130.0, description="Span in MHz"),
    points: int = Query(451, description="Number of scan points"),
):
    device.require_connection()

    start = (center_mhz - span_mhz / 2) * 1e6
    stop = (center_mhz + span_mhz / 2) * 1e6

    with device.lock:
        device.flush()
        sa = device.sa
        sa.set_frequencies(start, stop, points)

        segment_length = 101
        all_data = []
        freqs = sa.frequencies
        remaining = freqs.copy()
        while len(remaining) > 0:
            seg_start = remaining[0]
            seg_stop = remaining[segment_length - 1] if len(remaining) >= segment_length else remaining[-1]
            length = segment_length if len(remaining) >= segment_length else len(remaining)
            sa.send_command("scan %d %d %d\r" % (seg_start, seg_stop, length))
            all_data.extend(sa.data(0))
            remaining = remaining[segment_length:]
        sa.resume()

    amplitudes = np.array(all_data)
    n = min(len(freqs), len(amplitudes))
    freqs_mhz = (freqs[:n] / 1e6).tolist()
    amps = amplitudes[:n].tolist()
    noise = float(np.median(amplitudes[:n])) if n > 0 else -100.0

    # Detect monitored targets
    detections = {}
    for label, target_hz in device.targets.items():
        target_mhz = target_hz / 1e6
        if n > 0 and freqs_mhz[0] <= target_mhz <= freqs_mhz[-1]:
            idx = int(np.argmin(np.abs(np.array(freqs_mhz) - target_mhz)))
            level = amps[idx]
            snr = level - noise
            detections[label] = {
                "frequency_mhz": target_mhz,
                "level_dbm": round(level, 1),
                "snr_db": round(snr, 1),
                "detected": snr >= 10,
                "weak": 3 <= snr < 10,
            }

    peak_idx = int(np.argmax(amplitudes[:n])) if n > 0 else 0

    return {
        "timestamp": datetime.now().isoformat(),
        "center_mhz": center_mhz,
        "span_mhz": span_mhz,
        "points": n,
        "noise_floor_dbm": round(noise, 1),
        "peak": {
            "frequency_mhz": round(freqs_mhz[peak_idx], 3) if n > 0 else None,
            "level_dbm": round(amps[peak_idx], 1) if n > 0 else None,
        },
        "detections": detections,
        "frequencies_mhz": freqs_mhz,
        "amplitudes_dbm": amps,
    }

# =====================================================================
# Spot measurement
# =====================================================================

def _spot_measure(sa, freq_hz, bw=50000):
    """Narrow scan around a frequency, return peak of center points."""
    start = freq_hz - bw
    stop = freq_hz + bw
    sa.send_command("scan %d %d 11\r" % (start, stop))
    data = sa.data(0)
    if len(data) > 0:
        mid = len(data) // 2
        return float(np.max(data[max(0, mid - 2):mid + 3]))
    return None


@app.get("/measure", tags=["Spectrum"])
def measure(
    frequency_mhz: float = Query(..., description="Frequency to measure in MHz"),
    bandwidth_khz: float = Query(50.0, description="Measurement bandwidth +/- in kHz"),
):
    device.require_connection()
    freq_hz = frequency_mhz * 1e6
    bw_hz = bandwidth_khz * 1e3

    with device.lock:
        device.flush()
        level = _spot_measure(device.sa, freq_hz, bw_hz)
        device.sa.resume()

    if level is None:
        raise HTTPException(status_code=500, detail="Measurement returned no data")

    return {
        "timestamp": datetime.now().isoformat(),
        "frequency_mhz": frequency_mhz,
        "bandwidth_khz": bandwidth_khz,
        "level_dbm": round(level, 1),
    }


@app.get("/measure/targets", tags=["Spectrum"])
def measure_targets():
    """Measure all target frequencies (315 MHz and 433.92 MHz)."""
    device.require_connection()
    results = {}

    with device.lock:
        device.flush()
        for label, freq_hz in device.targets.items():
            level = _spot_measure(device.sa, freq_hz)
            device.sa.resume()
            if level is not None:
                results[label] = {
                    "frequency_hz": freq_hz,
                    "level_dbm": round(level, 1),
                }

    return {
        "timestamp": datetime.now().isoformat(),
        "measurements": results,
    }

# =====================================================================
# Sweep configuration & raw data
# =====================================================================

@app.post("/sweep", tags=["Spectrum"])
def set_sweep(req: SweepRequest):
    device.require_connection()
    with device.lock:
        device.flush()
        if req.start_hz is not None:
            device.sa.send_command("sweep start %d\r" % req.start_hz)
        if req.stop_hz is not None:
            device.sa.send_command("sweep stop %d\r" % req.stop_hz)
    return {"status": "ok", "start_hz": req.start_hz, "stop_hz": req.stop_hz}


@app.get("/frequencies", tags=["Spectrum"])
def get_frequencies():
    device.require_connection()
    with device.lock:
        device.flush()
        device.sa.fetch_frequencies()
        freqs = device.sa.frequencies
    return {
        "count": len(freqs),
        "frequencies_hz": freqs.tolist(),
        "range_mhz": {
            "start": round(freqs[0] / 1e6, 3),
            "stop": round(freqs[-1] / 1e6, 3),
        },
    }


@app.get("/data/{channel}", tags=["Spectrum"])
def get_data(channel: int = 0):
    if channel not in (0, 1):
        raise HTTPException(status_code=400, detail="Channel must be 0 or 1")
    device.require_connection()
    with device.lock:
        device.flush()
        data = device.sa.data(channel)
    return {
        "channel": channel,
        "count": len(data),
        "values_dbm": data.tolist(),
    }

# =====================================================================
# Survey
# =====================================================================

@app.post("/survey/waypoint", tags=["Survey"])
def add_waypoint(req: WaypointRequest):
    """Mark a waypoint: measures target frequencies and saves with location."""
    device.require_connection()

    with device.lock:
        device.flush()
        levels = {}
        for label, freq_hz in device.targets.items():
            level = _spot_measure(device.sa, freq_hz)
            device.sa.resume()
            if level is not None:
                levels[label] = round(level, 1)

    if not levels:
        raise HTTPException(status_code=500, detail="No measurement data returned")

    wp = {
        "id": len(device.survey_waypoints) + 1,
        "label": req.label,
        "time": datetime.now().isoformat(),
        "levels": levels,
    }
    if req.lat is not None:
        wp["lat"] = req.lat
        wp["lon"] = req.lon
        wp["gps_accuracy"] = req.gps_accuracy

    device.survey_waypoints.append(wp)

    return {"status": "ok", "waypoint": wp}


@app.get("/survey/waypoints", tags=["Survey"])
def list_waypoints():
    wps = device.survey_waypoints
    summary = {}
    for label in device.targets:
        vals = [wp["levels"][label] for wp in wps if label in wp.get("levels", {})]
        if vals:
            summary[label] = {
                "count": len(vals),
                "strongest_dbm": round(max(vals), 1),
                "weakest_dbm": round(min(vals), 1),
                "average_dbm": round(float(np.mean(vals)), 1),
            }
    return {
        "count": len(wps),
        "waypoints": wps,
        "summary": summary,
    }


@app.delete("/survey/waypoints", tags=["Survey"])
def clear_waypoints():
    device.survey_waypoints = []
    device.survey_readings = []
    return {"status": "cleared"}


@app.get("/survey/export", tags=["Survey"])
def export_survey():
    return {
        "survey_date": datetime.now().isoformat(),
        "device": {
            "port": device.port,
            "firmware": device.device_info,
        },
        "targets": dict(device.targets),
        "waypoints": device.survey_waypoints,
        "total_waypoints": len(device.survey_waypoints),
    }

# =====================================================================
# Targets configuration
# =====================================================================

@app.get("/targets", tags=["Config"])
def get_targets():
    """List all monitored frequencies."""
    return {
        "targets": {
            label: {"frequency_hz": hz, "frequency_mhz": round(hz / 1e6, 6)}
            for label, hz in device.targets.items()
        }
    }


@app.post("/targets", tags=["Config"])
def add_target(req: TargetRequest):
    """Add or update a monitored frequency."""
    device.targets[req.label] = int(req.frequency_hz)
    save_presets(device.scan_presets, device.targets)
    return {"status": "ok", "label": req.label, "frequency_hz": int(req.frequency_hz)}


@app.delete("/targets/{label}", tags=["Config"])
def delete_target(label: str):
    """Delete a monitored frequency by label (URL-encode spaces as %20)."""
    if label not in device.targets:
        raise HTTPException(status_code=404, detail=f"Target '{label}' not found")
    if len(device.targets) <= 1:
        raise HTTPException(status_code=400, detail="Cannot delete the last target frequency")
    del device.targets[label]
    save_presets(device.scan_presets, device.targets)
    return {"status": "deleted", "label": label}


# =====================================================================
# Presets configuration
# =====================================================================

@app.get("/presets", tags=["Config"])
def get_presets():
    """List all scan presets."""
    return {
        "presets": {
            name: {"center_mhz": round(cfg["center"] / 1e6, 6), "span_mhz": round(cfg["span"] / 1e6, 6)}
            for name, cfg in device.scan_presets.items()
        }
    }


@app.post("/presets", tags=["Config"])
def add_preset(req: PresetRequest):
    """Save or overwrite a scan preset."""
    device.scan_presets[req.name] = {
        "center": req.center_mhz * 1e6,
        "span":   req.span_mhz   * 1e6,
    }
    save_presets(device.scan_presets, device.targets)
    return {"status": "ok", "name": req.name}


@app.delete("/presets/{name}", tags=["Config"])
def delete_preset(name: str):
    """Delete a scan preset by name (URL-encode spaces as %20)."""
    if name not in device.scan_presets:
        raise HTTPException(status_code=404, detail=f"Preset '{name}' not found")
    if len(device.scan_presets) <= 1:
        raise HTTPException(status_code=400, detail="Cannot delete the last preset")
    del device.scan_presets[name]
    save_presets(device.scan_presets, device.targets)
    return {"status": "deleted", "name": name}


# =====================================================================
# Raw command
# =====================================================================

@app.post("/command", tags=["Advanced"])
def send_command(req: CommandRequest):
    """Send a raw command to the tinySA and return the response."""
    device.require_connection()
    with device.lock:
        device.flush()
        data = device.sa.cmd(req.command)
    lines = [l.strip() for l in data.strip().split('\n') if l.strip()]
    return {
        "command": req.command,
        "response": lines,
        "raw": data,
    }

# =====================================================================
# Screen capture
# =====================================================================

@app.get("/capture", tags=["Device"])
def capture_screen():
    """Capture the tinySA screen and return as PNG."""
    device.require_connection()
    try:
        with device.lock:
            device.flush()
            img = device.sa.capture()
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        return StreamingResponse(buf, media_type="image/png")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Capture failed: {str(e)}")

# =====================================================================
# Startup / Shutdown
# =====================================================================

@app.on_event("startup")
async def startup():
    """Auto-connect on startup if device is available."""
    try:
        port = getport()
        sa = tinySA(port)
        sa.open()
        info = sa.cmd("version").strip().split('\n')[0].strip()
        device.sa = sa
        device.port = port
        device.device_info = info
        device.connected = True
        print(f"tinySA connected on {port} — firmware: {info}")
    except Exception as e:
        print(f"tinySA not found at startup: {e}")
        print("Use POST /device/connect to connect manually.")


@app.on_event("shutdown")
async def shutdown():
    if device.sa:
        try:
            device.sa.close()
        except Exception:
            pass
