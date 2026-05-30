#!/usr/bin/env python3
"""tinySA Connection Tester — verifies serial communication with the Spectrum Analyzer."""

import sys
import time
from serial.tools import list_ports
from tinysa.device import VID, PID, getport, tinySA


def print_status(label, passed, detail=""):
    icon = "PASS" if passed else "FAIL"
    msg = f"  [{icon}] {label}"
    if detail:
        msg += f" — {detail}"
    print(msg)


def test_device_detection():
    """Check if the tinySA is detected on USB."""
    print("\n1. Device Detection")
    print("-" * 40)
    try:
        port = getport()
        print_status("USB device found", True, f"port: {port}")
        return port
    except OSError:
        print_status("USB device found", False, f"No device with VID=0x{VID:04X} PID=0x{PID:04X}")
        # List what IS connected for debugging
        devices = list_ports.comports()
        if devices:
            print("\n  Connected COM ports:")
            for d in devices:
                vid = f"0x{d.vid:04X}" if d.vid else "N/A"
                pid = f"0x{d.pid:04X}" if d.pid else "N/A"
                print(f"    {d.device}  VID={vid}  PID={pid}  desc={d.description}")
        else:
            print("  No COM ports detected at all.")
        return None


def test_serial_open(sa):
    """Open the serial connection."""
    print("\n2. Serial Connection")
    print("-" * 40)
    try:
        sa.open()
        print_status("Serial port opened", True, f"baud={sa.serial.baudrate}")
        return True
    except Exception as e:
        print_status("Serial port opened", False, str(e))
        return False


def test_command_response(sa):
    """Send 'info' command and check for a response."""
    print("\n3. Command / Response")
    print("-" * 40)
    try:
        data = sa.cmd("info")
        lines = [l.strip() for l in data.strip().split('\n') if l.strip()]
        if lines:
            print_status("'info' command", True, f"{len(lines)} line(s) returned")
            for line in lines:
                print(f"       {line}")
            return True
        else:
            print_status("'info' command", False, "empty response")
            return False
    except Exception as e:
        print_status("'info' command", False, str(e))
        return False


def test_version(sa):
    """Query firmware version."""
    print("\n4. Firmware Version")
    print("-" * 40)
    try:
        data = sa.cmd("version")
        version = data.strip().split('\n')[0].strip() if data.strip() else ""
        if version:
            print_status("Version query", True, version)
            return True
        else:
            print_status("Version query", False, "no version string returned")
            return False
    except Exception as e:
        print_status("Version query", False, str(e))
        return False


def test_temperature(sa):
    """Read internal temperature sensor."""
    print("\n5. Temperature Reading")
    print("-" * 40)
    try:
        temp = sa.temperature()
        if temp is not None:
            print_status("Temperature", True, f"{temp:.1f}")
            return True
        else:
            print_status("Temperature", False, "no reading")
            return False
    except Exception as e:
        print_status("Temperature", False, str(e))
        return False


def test_frequencies(sa):
    """Fetch the current frequency list."""
    print("\n6. Frequency Data")
    print("-" * 40)
    try:
        sa.fetch_frequencies()
        freqs = sa.frequencies
        if freqs is not None and len(freqs) > 0:
            lo = freqs[0] / 1e6
            hi = freqs[-1] / 1e6
            print_status("Fetch frequencies", True, f"{len(freqs)} points, {lo:.2f}–{hi:.2f} MHz")
            return True
        else:
            print_status("Fetch frequencies", False, "no frequency data")
            return False
    except Exception as e:
        print_status("Fetch frequencies", False, str(e))
        return False


def test_sweep_data(sa):
    """Read a single sweep of measurement data."""
    print("\n7. Sweep Data")
    print("-" * 40)
    try:
        d = sa.data(0)
        if d is not None and len(d) > 0:
            print_status("Read sweep (data 0)", True,
                         f"{len(d)} points, min={d.min():.1f} dBm, max={d.max():.1f} dBm")
            return True
        else:
            print_status("Read sweep (data 0)", False, "no data returned")
            return False
    except Exception as e:
        print_status("Read sweep (data 0)", False, str(e))
        return False


def main():
    print("=" * 50)
    print("  tinySA Connection Tester")
    print("=" * 50)

    results = {}

    # --- 1. Detection ---
    port = test_device_detection()
    results["detection"] = port is not None
    if port is None:
        print("\nCannot continue without a detected device.")
        summarize(results)
        return 1

    # --- 2. Serial open ---
    sa = tinySA(port)
    results["serial"] = test_serial_open(sa)
    if not results["serial"]:
        print("\nCannot continue without a serial connection.")
        summarize(results)
        return 1

    # --- 3–7. Communication tests ---
    results["command"]     = test_command_response(sa)
    results["version"]     = test_version(sa)
    results["temperature"] = test_temperature(sa)
    results["frequencies"] = test_frequencies(sa)
    results["sweep"]       = test_sweep_data(sa)

    # --- Cleanup ---
    sa.close()
    print_status("Serial port closed", True)

    return summarize(results)


def summarize(results):
    total = len(results)
    passed = sum(1 for v in results.values() if v)
    failed = total - passed

    print("\n" + "=" * 50)
    print(f"  Results: {passed}/{total} passed", end="")
    if failed:
        print(f"  ({failed} FAILED)")
    else:
        print("  — all good!")
    print("=" * 50)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
