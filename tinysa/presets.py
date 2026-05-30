#!/usr/bin/env python3
"""Shared preset persistence for scan configurations and monitored frequencies.

File format (presets.json) stores MHz values for human readability.
All load/save functions work in Hz internally.
"""
import json
import os

# presets.json lives at the project root, one level above this package directory
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRESETS_FILE = os.path.join(_PROJECT_ROOT, "presets.json")

_DEFAULT_SCAN_PRESETS = {
    "315 MHz":     {"center": 315e6,    "span": 2e6},
    "433.92 MHz":  {"center": 433.92e6, "span": 2e6},
    "Both (wide)": {"center": 374.46e6, "span": 130e6},
}

_DEFAULT_TARGETS = {
    "315.000 MHz": 315_000_000,
    "433.920 MHz": 433_920_000,
}


def load_presets():
    """Return (scan_presets, monitor_targets) with all values in Hz.

    scan_presets  : {name: {"center": hz, "span": hz}}
    monitor_targets: {label: hz}
    Falls back to built-in defaults if the file is missing or corrupt.
    """
    if os.path.exists(PRESETS_FILE):
        try:
            with open(PRESETS_FILE) as f:
                data = json.load(f)

            scan_presets = {
                name: {
                    "center": cfg["center_mhz"] * 1e6,
                    "span":   cfg["span_mhz"]   * 1e6,
                }
                for name, cfg in data.get("scan_presets", {}).items()
            }

            targets = {
                label: int(mhz * 1e6)
                for label, mhz in data.get("monitor_targets", {}).items()
            }

            return (
                scan_presets or _DEFAULT_SCAN_PRESETS.copy(),
                targets      or _DEFAULT_TARGETS.copy(),
            )
        except Exception:
            pass

    return _DEFAULT_SCAN_PRESETS.copy(), _DEFAULT_TARGETS.copy()


def save_presets(scan_presets_hz, monitor_targets_hz):
    """Persist presets to disk. Converts Hz → MHz for storage.

    scan_presets_hz   : {name: {"center": hz, "span": hz}}
    monitor_targets_hz: {label: hz}
    """
    data = {
        "scan_presets": {
            name: {
                "center_mhz": round(cfg["center"] / 1e6, 6),
                "span_mhz":   round(cfg["span"]   / 1e6, 6),
            }
            for name, cfg in scan_presets_hz.items()
        },
        "monitor_targets": {
            label: round(hz / 1e6, 6)
            for label, hz in monitor_targets_hz.items()
        },
    }
    with open(PRESETS_FILE, "w") as f:
        json.dump(data, f, indent=2)
