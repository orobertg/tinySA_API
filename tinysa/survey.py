#!/usr/bin/env python3
"""
tinySA Field Survey Tool
========================
Monitors 315 MHz and 433.92 MHz while walking an area.
Mark waypoints as you move, then generates a signal strength heatmap.

Usage:
    python -m tinysa.survey

Controls (while running):
    SPACE  or  w  — mark a waypoint at current position
    g             — enter GPS coordinates manually (lat, lon)
    p             — pause/resume logging
    q             — stop survey and generate report

Grid mode (default):
    You define a grid label (e.g., A1, A2, B1...) at each waypoint.

GPS mode:
    Enter lat/lon at each waypoint for real-world mapping.
"""

import sys
import os
import time
import json
import threading
import numpy as np
from datetime import datetime
from tinysa.device import tinySA, getport
from tinysa.presets import load_presets

# --- Config: loaded from presets.json if present, otherwise built-in defaults ---
_, TARGET_FREQS = load_presets()
POLL_INTERVAL = 0.3  # seconds between measurements
SURVEY_FILE = "survey_data.json"


class FieldSurvey:
    def __init__(self):
        self.sa = None
        self.running = False
        self.paused = False
        self.readings = []       # all timed readings
        self.waypoints = []      # marked locations with readings
        self.current_readings = {}  # rolling buffer per frequency
        self.lock = threading.Lock()
        self.waypoint_counter = 0

    def connect(self):
        print("Connecting to tinySA...")
        port = getport()
        self.sa = tinySA(port)
        self.sa.open()
        print(f"  Connected on {port}")

        # Set to low input mode for receiving
        self.sa.set_low_input()
        print("  Mode: low input (receiver)")
        print()

    def measure_targets(self):
        """Measure all target frequencies using hop command. Returns dict of freq_label: dBm."""
        results = {}
        for label, freq_hz in TARGET_FREQS.items():
            try:
                level = self.sa.measure(freq_hz)
                if level is not None:
                    results[label] = level
            except Exception:
                pass
        return results

    def polling_loop(self):
        """Background thread: continuously measures target frequencies."""
        while self.running:
            if self.paused:
                time.sleep(0.1)
                continue

            results = self.measure_targets()
            ts = time.time()
            timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]

            with self.lock:
                self.current_readings = results
                self.readings.append({
                    "timestamp": timestamp,
                    "epoch": ts,
                    "levels": dict(results),
                })

            time.sleep(POLL_INTERVAL)

    def mark_waypoint(self, label=None, lat=None, lon=None):
        """Snapshot current readings at a named location."""
        with self.lock:
            levels = dict(self.current_readings)

        if not levels:
            print("  No readings yet, wait a moment...")
            return

        self.waypoint_counter += 1
        if label is None:
            label = f"WP{self.waypoint_counter:03d}"

        wp = {
            "id": self.waypoint_counter,
            "label": label,
            "time": datetime.now().strftime("%H:%M:%S"),
            "levels": levels,
        }
        if lat is not None and lon is not None:
            wp["lat"] = lat
            wp["lon"] = lon

        self.waypoints.append(wp)

        # Display
        print(f"\n  >>> Waypoint {label} marked <<<")
        for freq, dbm in levels.items():
            bar = self._signal_bar(dbm)
            print(f"      {freq}: {dbm:7.1f} dBm  {bar}")
        print()

    def _signal_bar(self, dbm, min_dbm=-100, max_dbm=-30):
        """ASCII bar for signal strength."""
        width = 30
        normalized = max(0, min(1, (dbm - min_dbm) / (max_dbm - min_dbm)))
        filled = int(normalized * width)
        bar = "#" * filled + "-" * (width - filled)
        if normalized > 0.7:
            return f"[{bar}] STRONG"
        elif normalized > 0.3:
            return f"[{bar}]"
        else:
            return f"[{bar}] weak"

    def display_live(self):
        """Print current readings to terminal."""
        with self.lock:
            readings = dict(self.current_readings)

        if not readings:
            return

        parts = []
        for freq, dbm in readings.items():
            bar = self._signal_bar(dbm)
            parts.append(f"{freq}: {dbm:7.1f} dBm {bar}")

        status = "PAUSED" if self.paused else "LIVE"
        line = f"  [{status}] " + "  |  ".join(parts)
        # Overwrite current line
        print(f"\r{line}", end="", flush=True)

    def save_data(self):
        """Save all readings and waypoints to JSON."""
        data = {
            "survey_date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "targets": {k: v for k, v in TARGET_FREQS.items()},
            "waypoints": self.waypoints,
            "total_readings": len(self.readings),
            "readings": self.readings,
        }
        with open(SURVEY_FILE, "w") as f:
            json.dump(data, f, indent=2)
        print(f"\n  Survey data saved to {SURVEY_FILE}")

    def generate_report(self):
        """Print summary and generate heatmap visualization."""
        print("\n" + "=" * 60)
        print("  FIELD SURVEY REPORT")
        print("=" * 60)
        print(f"  Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"  Total readings: {len(self.readings)}")
        print(f"  Waypoints: {len(self.waypoints)}")

        if not self.waypoints:
            print("\n  No waypoints marked. No heatmap to generate.")
            return

        # Per-frequency summary across waypoints
        for freq_label in TARGET_FREQS:
            print(f"\n  --- {freq_label} ---")
            wp_levels = []
            for wp in self.waypoints:
                if freq_label in wp["levels"]:
                    wp_levels.append((wp["label"], wp["levels"][freq_label]))

            if not wp_levels:
                print("    No data")
                continue

            wp_levels.sort(key=lambda x: x[1], reverse=True)
            strongest = wp_levels[0]
            weakest = wp_levels[-1]
            avg = np.mean([l for _, l in wp_levels])

            print(f"    Strongest: {strongest[0]} at {strongest[1]:.1f} dBm")
            print(f"    Weakest:   {weakest[0]} at {weakest[1]:.1f} dBm")
            print(f"    Average:   {avg:.1f} dBm")
            print(f"    Range:     {strongest[1] - weakest[1]:.1f} dB")
            print()
            print("    Waypoint ranking (strongest to weakest):")
            for label, dbm in wp_levels:
                bar = self._signal_bar(dbm)
                print(f"      {label:>8s}: {dbm:7.1f} dBm  {bar}")

        # Generate heatmap plot
        self._generate_heatmap()

    def _generate_heatmap(self):
        """Generate a visual heatmap from waypoint data."""
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            import matplotlib.colors as mcolors
        except ImportError:
            print("\n  matplotlib not installed, skipping heatmap image.")
            return

        has_gps = all("lat" in wp and "lon" in wp for wp in self.waypoints)

        for freq_label in TARGET_FREQS:
            labels = []
            values = []
            xs = []
            ys = []

            for i, wp in enumerate(self.waypoints):
                if freq_label not in wp["levels"]:
                    continue
                labels.append(wp["label"])
                values.append(wp["levels"][freq_label])
                if has_gps:
                    xs.append(wp["lon"])
                    ys.append(wp["lat"])
                else:
                    xs.append(i)
                    ys.append(0)

            if not values:
                continue

            fig, ax = plt.subplots(1, 1, figsize=(12, 6))

            if has_gps and len(values) >= 3:
                # Scatter plot with color = signal strength
                from scipy.interpolate import griddata

                xi = np.linspace(min(xs), max(xs), 100)
                yi = np.linspace(min(ys), max(ys), 100)
                xi, yi = np.meshgrid(xi, yi)

                try:
                    zi = griddata((xs, ys), values, (xi, yi), method="cubic")
                    cmap = plt.cm.RdYlGn  # red=weak, green=strong
                    im = ax.contourf(xi, yi, zi, levels=20, cmap=cmap)
                    plt.colorbar(im, ax=ax, label="dBm")
                except Exception:
                    pass

                sc = ax.scatter(xs, ys, c=values, cmap="RdYlGn", s=120,
                                edgecolors="black", linewidths=1.5, zorder=5)
                for x, y, lbl, val in zip(xs, ys, labels, values):
                    ax.annotate(f"{lbl}\n{val:.0f}dBm", (x, y),
                                textcoords="offset points", xytext=(0, 12),
                                ha="center", fontsize=8, fontweight="bold")
                ax.set_xlabel("Longitude")
                ax.set_ylabel("Latitude")
            else:
                # Bar chart for grid/sequential waypoints
                colors = plt.cm.RdYlGn(
                    [(v - min(values)) / (max(values) - min(values) + 0.01) for v in values]
                )
                bars = ax.bar(labels, values, color=colors, edgecolor="black", linewidth=0.8)
                ax.set_ylabel("Signal Strength (dBm)")
                ax.set_xlabel("Waypoint")

                for bar, val in zip(bars, values):
                    ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.5,
                            f"{val:.1f}", ha="center", va="bottom", fontsize=8,
                            fontweight="bold")

            freq_safe = freq_label.replace(" ", "_").replace(".", "p")
            ax.set_title(f"Signal Strength Map — {freq_label}")
            ax.grid(True, alpha=0.3)
            fig.tight_layout()

            filename = f"heatmap_{freq_safe}.png"
            fig.savefig(filename, dpi=150)
            plt.close(fig)
            print(f"\n  Heatmap saved: {filename}")

    def run(self):
        """Main survey loop."""
        self.connect()

        print("=" * 60)
        print("  FIELD SURVEY MODE")
        print("=" * 60)
        print(f"  Monitoring: {', '.join(TARGET_FREQS.keys())}")
        print(f"  Poll rate:  {POLL_INTERVAL}s")
        print()
        print("  Commands:")
        print("    w / ENTER  — mark waypoint (prompted for label)")
        print("    g          — mark waypoint with GPS coords")
        print("    p          — pause / resume")
        print("    q          — stop and generate report")
        print("=" * 60)
        print()

        # Start background polling
        self.running = True
        poll_thread = threading.Thread(target=self.polling_loop, daemon=True)
        poll_thread.start()

        # Wait for first reading
        time.sleep(1)

        try:
            while self.running:
                self.display_live()
                time.sleep(0.5)

                # Check for keyboard input (non-blocking on Windows)
                if self._key_available():
                    key = input("\n  > ").strip().lower()

                    if key == "q":
                        self.running = False
                    elif key == "p":
                        self.paused = not self.paused
                        state = "PAUSED" if self.paused else "RESUMED"
                        print(f"  [{state}]")
                    elif key == "g":
                        try:
                            label = input("  Waypoint label: ").strip() or None
                            coords = input("  Lat, Lon: ").strip()
                            lat, lon = [float(x.strip()) for x in coords.split(",")]
                            self.mark_waypoint(label=label, lat=lat, lon=lon)
                        except (ValueError, KeyboardInterrupt):
                            print("  Invalid coordinates, skipped.")
                    elif key in ("w", ""):
                        label = input("  Waypoint label (ENTER for auto): ").strip() or None
                        self.mark_waypoint(label=label)

        except KeyboardInterrupt:
            print("\n\n  Survey interrupted.")
            self.running = False

        # Cleanup
        self.running = False
        print("\n  Stopping measurements...")
        self.sa.close()

        # Report
        self.save_data()
        self.generate_report()
        print("\n  Survey complete.\n")

    def _key_available(self):
        """Check if keyboard input is waiting (Windows)."""
        try:
            import msvcrt
            return msvcrt.kbhit()
        except ImportError:
            # Unix fallback
            import select
            return select.select([sys.stdin], [], [], 0)[0] != []


if __name__ == "__main__":
    survey = FieldSurvey()
    survey.run()
