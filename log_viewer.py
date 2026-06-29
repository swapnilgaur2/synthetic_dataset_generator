"""
log_viewer.py
─────────────────────────────────────────────────────────────────────
Real-time Project-Wide Log Viewer UI
─────────────────────────────────────────────────────────────────────
Launch this alongside Streamlit to see exactly what every module
(Sampler, RowBuilder, NoiseInjector, etc.) is doing in real time.
"""

import time
import streamlit as st
from pathlib import Path

st.set_page_config(
    page_title="Generator Live Logs",
    page_icon="📜",
    layout="wide"
)

st.title("📜 Supply Chain Generator — Live Logs")
st.caption("Real-time view of module interactions. Refresh or auto-update enabled.")

# Auto-refresh toggle
auto_refresh = st.toggle("Auto Refresh (every 2 seconds)", value=True)

log_container = st.empty()

def get_latest_log_file():
    log_dir = Path("logs")
    if not log_dir.exists():
        return None
    log_files = list(log_dir.glob("*.log"))
    if not log_files:
        return None
    return max(log_files, key=lambda p: p.stat().st_mtime)

def display_logs():
    latest = get_latest_log_file()
    if not latest:
        log_container.info("No log files found yet. Start generation in the main app.")
        return

    try:
        with open(latest, "r", encoding="utf-8") as f:
            lines = f.readlines()[-500:]  # Last 500 lines
            content = "".join(lines)
            log_container.code(content, language="text")
            st.caption(f"Showing latest log: {latest.name} | {len(lines)} lines")
    except Exception as e:
        log_container.error(f"Error reading log: {e}")

# Main loop
if auto_refresh:
    placeholder = st.empty()
    while True:
        with placeholder.container():
            display_logs()
        time.sleep(2)
else:
    if st.button("🔄 Refresh Logs", use_container_width=True):
        display_logs()