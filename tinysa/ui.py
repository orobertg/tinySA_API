#!/usr/bin/env python3
"""tinySA Spectrum Analyzer — Streamlit UI with Spectrum Analyzer + Field Survey modes."""

import streamlit as st
import streamlit.components.v1 as components
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import time
import os
import json
from datetime import datetime
from tinysa.device import tinySA, getport
from tinysa.presets import load_presets, save_presets

st.set_page_config(page_title="tinySA Spectrum Analyzer", layout="wide")

SNR_STRONG = 10
SNR_WEAK = 3
WATERFALL_MAX_ROWS = 50

# Colour cycle for an arbitrary number of monitored frequencies
_FREQ_COLORS = ["#00ccff", "#ff6699", "#ffaa00", "#00ff88", "#aa88ff", "#ff8800", "#ffffff"]

# =====================================================================
# Connection management
# =====================================================================

def connect_sa():
    if "sa" in st.session_state and st.session_state.sa is not None:
        sa = st.session_state.sa
        if sa.serial and sa.serial.is_open:
            return sa, st.session_state.get("device_info", "unknown")
        st.session_state.sa = None
    port = getport()
    sa = tinySA(port)
    sa.open()
    info = sa.cmd("version").strip().split('\n')[0].strip()
    st.session_state.sa = sa
    st.session_state.device_info = info
    return sa, info


def disconnect_sa():
    if "sa" in st.session_state and st.session_state.sa is not None:
        try:
            st.session_state.sa.close()
        except Exception:
            pass
        st.session_state.sa = None


def flush_serial(sa):
    sa.serial.reset_input_buffer()
    for _ in range(2):
        sa.serial.write(b"\r")
        sa.fetch_data()
        sa.serial.reset_input_buffer()


def connection_recovery_ui():
    st.markdown("---")
    st.subheader("Connection Recovery")
    rc1, rc2, rc3 = st.columns(3)
    with rc1:
        if st.button("Reconnect", type="primary", use_container_width=True):
            disconnect_sa()
            st.rerun()
    with rc2:
        if st.button("Release Port & Reconnect", use_container_width=True):
            disconnect_sa()
            try:
                import serial
                s = serial.Serial()
                s.port = getport()
                if s.is_open:
                    s.close()
            except Exception:
                pass
            st.rerun()
    with rc3:
        if st.button("Kill App & Exit", type="secondary", use_container_width=True):
            disconnect_sa()
            os._exit(0)
    st.info(
        "**Troubleshooting tips:**\n"
        "- Unplug and replug the tinySA USB cable\n"
        "- Check that no other program has the COM port open\n"
        "- Linux: confirm you are in the `dialout` group (`groups $USER`)"
    )


# =====================================================================
# Spectrum analyzer functions
# =====================================================================

def do_scan(sa, center, span, points=451):
    start = center - span / 2
    stop  = center + span / 2
    flush_serial(sa)
    sa.set_frequencies(start, stop, points)

    segment_length = 101
    all_data = []
    remaining = sa.frequencies.copy()
    while len(remaining) > 0:
        seg_start = remaining[0]
        seg_stop  = remaining[segment_length - 1] if len(remaining) >= segment_length else remaining[-1]
        length    = segment_length if len(remaining) >= segment_length else len(remaining)
        sa.send_scan(seg_start, seg_stop, length)
        all_data.extend(sa.data(0))
        remaining = remaining[segment_length:]
    sa.resume()

    amplitudes = np.array(all_data)
    n = min(len(sa.frequencies), len(amplitudes))
    return sa.frequencies[:n] / 1e6, amplitudes[:n]


def classify_signal(snr):
    if snr >= SNR_STRONG:
        return "DETECTED", "#00ff88", "star"
    elif snr >= SNR_WEAK:
        return "WEAK", "#ffaa00", "diamond"
    else:
        return "NONE", "#666666", "x"


# =====================================================================
# Survey functions
# =====================================================================

def measure_targets(sa):
    """Spot measurement of all monitored frequencies using narrow scan."""
    targets = st.session_state.monitor_targets
    flush_serial(sa)
    results = {}
    bw = 50_000  # ±50 kHz around each target
    for label, freq_hz in targets.items():
        try:
            sa.send_command("scan %d %d 11\r" % (freq_hz - bw, freq_hz + bw))
            data = sa.data(0)
            if len(data) > 0:
                mid = len(data) // 2
                results[label] = round(float(np.max(data[max(0, mid - 2):mid + 3])), 1)
            sa.resume()
        except Exception:
            pass
    return results


def build_survey_heatmap(waypoints):
    """Build Plotly figures from waypoint data using the current monitored targets."""
    targets_mhz = {k: v / 1e6 for k, v in st.session_state.monitor_targets.items()}
    has_gps = any("lat" in wp and wp["lat"] is not None for wp in waypoints)
    figs = {}

    for freq_label in targets_mhz:
        wps = [wp for wp in waypoints if freq_label in wp.get("levels", {})]
        if not wps:
            continue

        labels = [wp["label"] for wp in wps]
        values = [wp["levels"][freq_label] for wp in wps]

        if has_gps and all("lat" in wp and wp["lat"] is not None for wp in wps):
            lats = [wp["lat"] for wp in wps]
            lons = [wp["lon"] for wp in wps]
            fig = go.Figure()
            fig.add_trace(go.Scattermapbox(
                lat=lats, lon=lons,
                mode="markers+text",
                marker=dict(
                    size=18, color=values, colorscale="RdYlGn",
                    cmin=min(values) - 5, cmax=max(values) + 5,
                    colorbar=dict(title="dBm"), showscale=True,
                ),
                text=[f"{l}<br>{v:.1f} dBm" for l, v in zip(labels, values)],
                textposition="top center", hoverinfo="text",
            ))
            fig.update_layout(
                mapbox=dict(
                    style="open-street-map",
                    center=dict(lat=float(np.mean(lats)), lon=float(np.mean(lons))),
                    zoom=17,
                ),
                title=f"Signal Map — {freq_label}",
                height=500, margin=dict(l=0, r=0, t=40, b=0),
            )
        else:
            vmin, vmax = min(values), max(values)
            spread = vmax - vmin if vmax != vmin else 1
            colors = [f"rgb({int(255*(1-(v-vmin)/spread))},{int(255*(v-vmin)/spread)},80)"
                      for v in values]
            fig = go.Figure(data=go.Bar(
                x=labels, y=values, marker_color=colors,
                text=[f"{v:.1f}" for v in values], textposition="outside",
            ))
            fig.update_layout(
                title=f"Signal Strength — {freq_label}",
                xaxis_title="Waypoint", yaxis_title="dBm",
                template="plotly_dark", height=400,
            )

        figs[freq_label] = fig

    return figs


# =====================================================================
# Session state init
# =====================================================================

if "waterfall" not in st.session_state:
    st.session_state.waterfall = []
if "detections" not in st.session_state:
    st.session_state.detections = []
if "survey_waypoints" not in st.session_state:
    st.session_state.survey_waypoints = []
if "survey_readings" not in st.session_state:
    st.session_state.survey_readings = []
if "survey_active" not in st.session_state:
    st.session_state.survey_active = False
if "scan_presets" not in st.session_state or "monitor_targets" not in st.session_state:
    _sp, _mt = load_presets()
    st.session_state.scan_presets = _sp
    st.session_state.monitor_targets = _mt

# =====================================================================
# Connect
# =====================================================================

try:
    sa, device_info = connect_sa()
    connected = True
except Exception:
    connected = False
    device_info = None

# =====================================================================
# Title / tabs
# =====================================================================

st.title("tinySA Spectrum Analyzer")

if connected:
    st.caption(f"Firmware: {device_info} | Port: {sa.dev}")
else:
    st.error("Could not connect to tinySA")
    connection_recovery_ui()
    st.stop()

tab_spectrum, tab_survey = st.tabs(["Spectrum Analyzer", "Field Survey"])

# =====================================================================
# TAB 1 — Spectrum Analyzer
# =====================================================================

with tab_spectrum:
    with st.sidebar:
        st.header("Spectrum Controls")

        # ── Preset selector ──────────────────────────────────────────
        preset_names = list(st.session_state.scan_presets.keys())
        preset = st.radio("Frequency Preset", preset_names, index=0)
        cfg = st.session_state.scan_presets[preset]

        st.subheader("Fine Tuning")
        center = st.number_input("Center (MHz)", value=cfg["center"] / 1e6, format="%.3f")
        span   = st.number_input("Span (MHz)",   value=cfg["span"]   / 1e6, min_value=0.1, format="%.3f")
        points = st.select_slider("Scan Points", options=[101, 201, 301, 451], value=451)

        center_hz = center * 1e6
        span_hz   = span   * 1e6

        # ── Manage Scan Presets ──────────────────────────────────────
        with st.expander("Manage Presets"):
            new_preset_name = st.text_input("Preset name", placeholder="e.g. 868 MHz ISM",
                                            key="new_preset_name")
            if st.button("Save Current Settings as Preset", use_container_width=True):
                name = new_preset_name.strip()
                if name:
                    st.session_state.scan_presets[name] = {"center": center_hz, "span": span_hz}
                    save_presets(st.session_state.scan_presets, st.session_state.monitor_targets)
                    st.toast(f"Saved preset '{name}'")
                    st.rerun()
                else:
                    st.warning("Enter a preset name first.")

            if st.session_state.scan_presets:
                st.divider()
                st.caption("Saved presets:")
                for pname in list(st.session_state.scan_presets.keys()):
                    p = st.session_state.scan_presets[pname]
                    pc1, pc2 = st.columns([4, 1])
                    pc1.caption(f"**{pname}** — {p['center']/1e6:.3f} MHz ± {p['span']/2e6:.3f}")
                    if pc2.button("✕", key=f"del_preset_{pname}", help="Delete"):
                        if len(st.session_state.scan_presets) > 1:
                            del st.session_state.scan_presets[pname]
                            save_presets(st.session_state.scan_presets, st.session_state.monitor_targets)
                            st.rerun()
                        else:
                            st.warning("Keep at least one preset.")

        # ── Monitored Frequencies ────────────────────────────────────
        with st.expander("Monitored Frequencies"):
            st.caption("Highlighted on the spectrum and measured during surveys.")
            for label in list(st.session_state.monitor_targets.keys()):
                freq_mhz = st.session_state.monitor_targets[label] / 1e6
                mc1, mc2 = st.columns([3, 1])
                mc1.caption(f"**{label}** — {freq_mhz:.3f} MHz")
                if mc2.button("✕", key=f"del_target_{label}", help="Remove"):
                    if len(st.session_state.monitor_targets) > 1:
                        del st.session_state.monitor_targets[label]
                        save_presets(st.session_state.scan_presets, st.session_state.monitor_targets)
                        st.rerun()
                    else:
                        st.warning("Keep at least one target.")

            st.divider()
            st.caption("Add a frequency to monitor:")
            new_t_label = st.text_input("Label", placeholder="e.g. 868 MHz", key="new_target_label")
            new_t_freq  = st.number_input("Frequency (MHz)", min_value=0.1, max_value=960.0,
                                          step=0.001, format="%.3f", value=868.0, key="new_target_freq")
            if st.button("Add Target Frequency", use_container_width=True, key="add_target_btn"):
                label = new_t_label.strip()
                if label:
                    st.session_state.monitor_targets[label] = int(new_t_freq * 1e6)
                    save_presets(st.session_state.scan_presets, st.session_state.monitor_targets)
                    st.rerun()
                else:
                    st.warning("Enter a label first.")

        st.divider()
        snr_threshold = st.slider("Detection threshold (dB)", 1, 20, SNR_STRONG)
        auto_refresh  = st.checkbox("Auto Refresh", value=False)
        refresh_rate  = st.slider("Refresh interval (s)", 1, 10, 2, disabled=not auto_refresh)

        sc1, sc2 = st.columns(2)
        scan_btn  = sc1.button("Scan Now", type="primary", use_container_width=True)
        clear_btn = sc2.button("Clear History", use_container_width=True)

        if clear_btn:
            st.session_state.waterfall  = []
            st.session_state.detections = []
            st.rerun()

        st.divider()
        dc1, dc2 = st.columns(2)
        with dc1:
            if st.button("Disconnect", use_container_width=True):
                disconnect_sa()
                st.rerun()
        with dc2:
            if st.button("Kill App", use_container_width=True):
                disconnect_sa()
                os._exit(0)

    # ── Live targets dict (MHz) ──────────────────────────────────────
    targets_mhz = {k: v / 1e6 for k, v in st.session_state.monitor_targets.items()}

    # ── Run scan ────────────────────────────────────────────────────
    if scan_btn or auto_refresh:
        with st.spinner("Scanning..."):
            freqs, amplitudes = do_scan(sa, center_hz, span_hz, points)

        if len(amplitudes) == 0:
            st.error("Scan returned no data.")
            st.stop()

        ts = time.strftime("%H:%M:%S")
        st.session_state.waterfall.append((ts, freqs.copy(), amplitudes.copy()))
        if len(st.session_state.waterfall) > WATERFALL_MAX_ROWS:
            st.session_state.waterfall = st.session_state.waterfall[-WATERFALL_MAX_ROWS:]

        noise = np.median(amplitudes)
        for label, freq_mhz in targets_mhz.items():
            if freqs[0] <= freq_mhz <= freqs[-1]:
                idx = np.argmin(np.abs(freqs - freq_mhz))
                snr = amplitudes[idx] - noise
                status, _, _ = classify_signal(snr)
                if snr >= SNR_WEAK:
                    st.session_state.detections.append({
                        "time": ts, "freq": label,
                        "level": f"{amplitudes[idx]:.1f} dBm",
                        "snr":   f"{snr:.1f} dB",
                        "status": status,
                    })
        st.session_state.detections = st.session_state.detections[-100:]
        st.session_state.last_scan = {"freqs": freqs, "amps": amplitudes, "time": ts}

    # ── Display ─────────────────────────────────────────────────────
    if "last_scan" in st.session_state:
        scan  = st.session_state.last_scan
        freqs = scan["freqs"]
        amps  = scan["amps"]
        noise = np.median(amps)

        col1, col2, col3, col4 = st.columns(4)
        peak_idx = np.argmax(amps)
        col1.metric("Peak",       f"{amps[peak_idx]:.1f} dBm")
        col2.metric("Peak Freq",  f"{freqs[peak_idx]:.3f} MHz")
        col3.metric("Noise Floor",f"{noise:.1f} dBm")
        col4.metric("Last Scan",  scan["time"])

        visible = {k: v for k, v in targets_mhz.items() if freqs[0] <= v <= freqs[-1]}
        if visible:
            cols = st.columns(len(visible))
            for col, (label, freq_mhz) in zip(cols, visible.items()):
                idx    = np.argmin(np.abs(freqs - freq_mhz))
                level  = amps[idx]
                snr    = level - noise
                status, color, _ = classify_signal(snr)
                with col:
                    if status == "DETECTED":
                        st.success(f"**{label}** — DETECTED  |  {level:.1f} dBm  |  SNR {snr:.1f} dB")
                    elif status == "WEAK":
                        st.warning(f"**{label}** — WEAK  |  {level:.1f} dBm  |  SNR {snr:.1f} dB")
                    else:
                        st.info(f"**{label}** — No signal  |  {level:.1f} dBm  |  SNR {snr:.1f} dB")

        # Spectrum chart
        st.subheader("Spectrum")
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=freqs, y=amps, mode="lines", name="Spectrum",
            line=dict(color="#00ccff", width=1.5),
            fill="tozeroy", fillcolor="rgba(0,204,255,0.1)",
        ))
        fig.add_hline(y=noise, line_dash="dot", line_color="#888888",
                      annotation_text=f"Noise floor {noise:.1f} dBm",
                      annotation_position="top left", annotation_font_color="#888888")
        fig.add_hline(y=noise + snr_threshold, line_dash="dash", line_color="#ffaa00",
                      annotation_text="Detection threshold",
                      annotation_position="top right", annotation_font_color="#ffaa00")

        for i, (label, freq_mhz) in enumerate(targets_mhz.items()):
            if freqs[0] <= freq_mhz <= freqs[-1]:
                idx    = np.argmin(np.abs(freqs - freq_mhz))
                level  = amps[idx]
                snr    = level - noise
                status, color, symbol = classify_signal(snr)
                fig.add_vline(x=freq_mhz, line_dash="dot", line_color=color, opacity=0.5)
                fig.add_trace(go.Scatter(
                    x=[freq_mhz], y=[level], mode="markers+text",
                    marker=dict(symbol=symbol,
                                size=18 if status == "DETECTED" else 14,
                                color=color, line=dict(width=2, color="white")),
                    text=[f"{label}<br>{level:.1f} dBm<br>SNR {snr:.1f} dB"],
                    textposition="top center", textfont=dict(color=color, size=11),
                    name=f"{label} [{status}]", showlegend=True,
                ))

        fig.update_layout(
            xaxis_title="Frequency (MHz)", yaxis_title="Amplitude (dBm)",
            template="plotly_dark", height=450,
            margin=dict(l=60, r=30, t=30, b=60),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            xaxis=dict(gridcolor="#333"), yaxis=dict(gridcolor="#333"),
        )
        st.plotly_chart(fig, use_container_width=True)

        # Waterfall
        wf_data = st.session_state.waterfall
        if len(wf_data) >= 2:
            st.subheader("Waterfall (Spectrogram)")
            ref_freqs = wf_data[-1][1]
            z_matrix  = []
            for _, wf_freqs, wf_amps in wf_data:
                row = wf_amps if len(wf_amps) == len(ref_freqs) else np.interp(ref_freqs, wf_freqs, wf_amps)
                z_matrix.append(row)
            z_matrix = np.array(z_matrix)

            wf_fig = go.Figure(data=go.Heatmap(
                z=z_matrix, x=ref_freqs, y=[w[0] for w in wf_data],
                colorscale=[[0,"#000020"],[0.3,"#0000aa"],[0.5,"#00ccff"],
                            [0.7,"#ffff00"],[0.85,"#ff6600"],[1,"#ff0000"]],
                colorbar=dict(title="dBm"),
                zmin=noise - 10, zmax=max(noise + 40, float(np.max(z_matrix))),
            ))
            for label, freq_mhz in targets_mhz.items():
                if ref_freqs[0] <= freq_mhz <= ref_freqs[-1]:
                    wf_fig.add_vline(x=freq_mhz, line_dash="dot", line_color="white", opacity=0.6,
                                     annotation_text=label, annotation_position="top",
                                     annotation_font=dict(color="white", size=10))
            wf_fig.update_layout(
                xaxis_title="Frequency (MHz)", yaxis_title="Time",
                template="plotly_dark", height=350, margin=dict(l=60, r=30, t=30, b=60),
            )
            st.plotly_chart(wf_fig, use_container_width=True)
        elif len(wf_data) == 1:
            st.caption("Waterfall will appear after 2+ scans.")

        # Detection log
        if st.session_state.detections:
            st.subheader("Detection Log")
            det_df = pd.DataFrame(st.session_state.detections).iloc[::-1].reset_index(drop=True)
            st.dataframe(det_df, use_container_width=True, hide_index=True)

        with st.expander("Raw Data"):
            st.dataframe(pd.DataFrame({"Frequency (MHz)": freqs, "Amplitude (dBm)": amps}),
                         use_container_width=True)

        if auto_refresh:
            time.sleep(refresh_rate)
            st.rerun()
    else:
        st.info("Press **Scan Now** or enable **Auto Refresh** to start.")


# =====================================================================
# TAB 2 — Field Survey
# =====================================================================

with tab_survey:
    st.subheader("Field Survey")

    target_list = ", ".join(st.session_state.monitor_targets.keys())
    st.markdown(
        f"Walk around an area while measuring **{target_list}**. "
        "Mark waypoints at each location to build a signal strength map. "
        "Add or remove monitored frequencies in the **Monitored Frequencies** panel in the sidebar."
    )

    sv_col1, sv_col2, sv_col3, sv_col4 = st.columns(4)
    with sv_col1:
        measure_btn = st.button("Measure Now", type="primary", use_container_width=True)
    with sv_col2:
        use_gps = st.checkbox("Use GPS (browser)", value=False,
                              help="Uses your browser/phone location")
    with sv_col3:
        if st.button("Clear Survey", use_container_width=True):
            st.session_state.survey_waypoints = []
            st.session_state.survey_readings  = []
            st.rerun()
    with sv_col4:
        auto_survey = st.checkbox("Auto-measure", value=False)

    wp_col1, wp_col2 = st.columns([1, 3])
    with wp_col1:
        wp_label = st.text_input(
            "Waypoint label",
            value=f"WP{len(st.session_state.survey_waypoints) + 1:03d}",
            help="Name this location (e.g., front_door, hallway, A1)")
    with wp_col2:
        if use_gps:
            st.caption("GPS coordinates will be captured from your browser when you mark a waypoint.")
            gps_manual = None
        else:
            gps_manual = st.text_input("Manual lat, lon (optional)",
                                       placeholder="e.g., 40.7128, -74.0060")

    mark_btn = st.button("Mark Waypoint + Measure", type="primary", use_container_width=True)

    # GPS injection
    gps_coords = None
    if use_gps and mark_btn:
        gps_result = components.html(
            """
            <div id="gps-status" style="color:#aaa;font-family:monospace;padding:8px;">
                Getting GPS location...
            </div>
            <script>
            const el = document.getElementById("gps-status");
            if (navigator.geolocation) {
                navigator.geolocation.getCurrentPosition(
                    (pos) => {
                        const d = {lat:pos.coords.latitude, lon:pos.coords.longitude,
                                   accuracy:pos.coords.accuracy};
                        el.innerHTML = "Lat: " + d.lat.toFixed(6) + " | Lon: " + d.lon.toFixed(6)
                                     + " | Accuracy: " + d.accuracy.toFixed(0) + "m";
                        window.sessionStorage.setItem("gps_data", JSON.stringify(d));
                        window.parent.postMessage(
                            {type:"streamlit:setComponentValue", value:JSON.stringify(d)}, "*");
                    },
                    (err) => { el.innerHTML = "GPS error: " + err.message;
                               el.style.color = "#ff6666"; },
                    {enableHighAccuracy:true, timeout:10000}
                );
            } else {
                el.innerHTML = "Geolocation not supported.";
                el.style.color = "#ff6666";
            }
            </script>
            """,
            height=40,
        )
        if gps_result:
            try:
                gps_coords = json.loads(gps_result)
            except (json.JSONDecodeError, TypeError):
                pass

    # Measurement
    if mark_btn or measure_btn or auto_survey:
        with st.spinner("Measuring..."):
            levels = measure_targets(sa)

        if levels:
            ts = datetime.now().strftime("%H:%M:%S")
            st.session_state.survey_readings.append({"time": ts, **levels})

            if mark_btn:
                wp = {
                    "id":     len(st.session_state.survey_waypoints) + 1,
                    "label":  wp_label,
                    "time":   ts,
                    "levels": levels,
                }
                if gps_coords and gps_coords.get("lat"):
                    wp["lat"] = gps_coords["lat"]
                    wp["lon"] = gps_coords["lon"]
                    wp["gps_accuracy"] = gps_coords.get("accuracy")
                elif gps_manual and "," in (gps_manual or ""):
                    try:
                        lat, lon = [float(x.strip()) for x in gps_manual.split(",")]
                        wp["lat"] = lat
                        wp["lon"] = lon
                    except ValueError:
                        pass
                st.session_state.survey_waypoints.append(wp)

            st.markdown("---")
            st.subheader("Current Reading")
            live_cols = st.columns(len(levels))
            for col, (freq_label, dbm) in zip(live_cols, levels.items()):
                with col:
                    norm = max(0.0, min(1.0, (dbm - (-100)) / ((-30) - (-100))))
                    if norm > 0.7:
                        st.success(f"**{freq_label}**\n\n**{dbm:.1f} dBm** — STRONG")
                    elif norm > 0.3:
                        st.warning(f"**{freq_label}**\n\n**{dbm:.1f} dBm** — Medium")
                    else:
                        st.error(f"**{freq_label}**\n\n**{dbm:.1f} dBm** — Weak")
                    st.progress(int(norm * 100))
        else:
            st.error("No measurement data returned.")

    # Waypoint table
    waypoints   = st.session_state.survey_waypoints
    targets_mhz = {k: v / 1e6 for k, v in st.session_state.monitor_targets.items()}

    if waypoints:
        st.markdown("---")
        st.subheader(f"Waypoints ({len(waypoints)})")

        wp_rows = []
        for wp in waypoints:
            row = {"#": wp["id"], "Label": wp["label"], "Time": wp["time"]}
            for freq_label in targets_mhz:
                row[freq_label] = (f"{wp['levels'][freq_label]} dBm"
                                   if freq_label in wp.get("levels", {}) else "N/A")
            row["Location"] = (f"{wp['lat']:.6f}, {wp['lon']:.6f}" if "lat" in wp else "—")
            wp_rows.append(row)
        st.dataframe(pd.DataFrame(wp_rows), use_container_width=True, hide_index=True)

        # Signal comparison chart
        st.subheader("Signal Comparison")
        comp_fig = go.Figure()
        wp_labels = [wp["label"] for wp in waypoints]
        for i, freq_label in enumerate(targets_mhz):
            color = _FREQ_COLORS[i % len(_FREQ_COLORS)]
            vals  = [wp["levels"].get(freq_label) for wp in waypoints]
            if any(v is not None for v in vals):
                comp_fig.add_trace(go.Bar(
                    x=wp_labels, y=vals, name=freq_label, marker_color=color,
                    text=[f"{v:.1f}" if v is not None else "" for v in vals],
                    textposition="outside",
                ))
        comp_fig.update_layout(
            barmode="group", template="plotly_dark", height=400,
            xaxis_title="Waypoint", yaxis_title="Signal Strength (dBm)",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        )
        st.plotly_chart(comp_fig, use_container_width=True)

        # Heatmap / map
        st.subheader("Signal Map")
        for freq_label, hfig in build_survey_heatmap(waypoints).items():
            st.plotly_chart(hfig, use_container_width=True)

        # Summary
        st.subheader("Summary")
        for freq_label in targets_mhz:
            wps_data = [(wp["label"], wp["levels"][freq_label])
                        for wp in waypoints if freq_label in wp.get("levels", {})]
            if not wps_data:
                continue
            wps_data.sort(key=lambda x: x[1], reverse=True)
            strongest = wps_data[0]
            weakest   = wps_data[-1]
            avg_val   = float(np.mean([v for _, v in wps_data]))
            s1, s2, s3, s4 = st.columns(4)
            s1.metric(f"{freq_label}", "Summary")
            s2.metric("Strongest", f"{strongest[1]:.1f} dBm", help=strongest[0])
            s3.metric("Weakest",   f"{weakest[1]:.1f} dBm",   help=weakest[0])
            s4.metric("Average",   f"{avg_val:.1f} dBm")

        # Export
        st.markdown("---")
        exp_col1, exp_col2 = st.columns(2)
        with exp_col1:
            survey_json = json.dumps({
                "survey_date":    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "targets":        dict(st.session_state.monitor_targets),
                "waypoints":      waypoints,
                "total_readings": len(st.session_state.survey_readings),
            }, indent=2)
            st.download_button(
                "Download Survey JSON", survey_json,
                file_name=f"survey_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
                mime="application/json", use_container_width=True,
            )
        with exp_col2:
            csv_rows = []
            for wp in waypoints:
                row = {"label": wp["label"], "time": wp["time"]}
                row.update(wp.get("levels", {}))
                if "lat" in wp:
                    row["lat"] = wp["lat"]
                    row["lon"] = wp["lon"]
                csv_rows.append(row)
            st.download_button(
                "Download Survey CSV", pd.DataFrame(csv_rows).to_csv(index=False),
                file_name=f"survey_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                mime="text/csv", use_container_width=True,
            )

    elif st.session_state.survey_readings:
        st.caption("Readings are being logged. Press **Mark Waypoint + Measure** to save a location.")

    if auto_survey:
        time.sleep(2)
        st.rerun()
