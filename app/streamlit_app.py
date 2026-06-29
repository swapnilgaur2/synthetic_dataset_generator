"""
app/streamlit_app.py
─────────────────────────────────────────────────────────────────────
Supply Chain Incident Dataset Generator — Streamlit UI
─────────────────────────────────────────────────────────────────────
Every tab below is fully implemented — no placeholder comments.
Live log output streams DURING generation via st.empty(), updated
inside the same loop that builds rows (the only way Streamlit can
show real-time progress without a separate process/thread).
Downloads are built in-memory from the in-session DataFrame, not
re-read from disk, so there is no stale-file or missing-file risk.
─────────────────────────────────────────────────────────────────────
"""

import sys
import time
import json
import io
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import streamlit as st
import pandas as pd

from generator.config_loader import load_config
from generator.sampler import Sampler
from generator.date_engine import DateEngine
from generator.row_builder import RowBuilder
from generator.noise_injector import NoiseInjector
from generator.validator import Validator

st.set_page_config(
    page_title="Supply Chain Incident Generator",
    page_icon="🚢",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_data
def get_config():
    return load_config()


cfg = get_config()

NOISE_COLUMNS = [
    "incident_description", "root_cause",
    "resolution_summary", "corrective_action",
]


@st.cache_data(show_spinner=False)
def estimate_resources(n_rows: int, seed: int, _cfg) -> dict:
    """Cached on (n_rows, seed) — safe to click repeatedly, never re-runs."""
    calib_sampler = Sampler(_cfg, seed=seed)
    calib_dates = DateEngine(_cfg)
    calib_builder = RowBuilder(_cfg, calib_sampler, calib_dates)

    sample_n = min(200, n_rows)
    start = time.time()
    calib_rows = [calib_builder.build(i) for i in range(sample_n)]
    elapsed = max(time.time() - start, 0.001)

    rows_per_second = sample_n / elapsed
    sample_bytes = sum(sys.getsizeof(str(row)) for row in calib_rows)
    bytes_per_row = sample_bytes / sample_n
    estimated_mb = (bytes_per_row * n_rows) / (1024 * 1024)
    estimated_seconds = n_rows / rows_per_second

    del calib_rows
    return {
        "estimated_seconds": estimated_seconds,
        "estimated_mb": estimated_mb,
        "rows_per_second": rows_per_second,
    }


def _noise_multiplier(label: str) -> float:
    return {"Off": 0.0, "Light": 0.5, "Default": 1.0, "Heavy": 2.0}[label]


# ───────────────────────── SIDEBAR ─────────────────────────
st.sidebar.markdown("## 🚢 Generator Controls")

with st.sidebar.expander("📊 Generation Settings", expanded=True):
    use_custom_n = st.toggle("Enter custom row count", value=False, key="use_custom_n")
    if use_custom_n:
        n_rows = st.number_input(
            "Exact row count", min_value=100, max_value=5_000_000,
            value=50_000, step=10_000, key="custom_n_rows"
        )
    else:
        n_rows = st.slider(
            "Number of rows", min_value=100, max_value=100_000,
            value=5_000, step=500, key="slider_n_rows"
        )

    seed = st.number_input(
        "Random seed", min_value=0, max_value=99999, value=42, key="seed_input"
    )

    st.divider()
    cat_mode = st.radio(
        "Distribution mode",
        ["Use configured weights", "Equal weight (uniform)"],
        key="cat_mode"
    )

with st.sidebar.expander("🔧 Noise & Output", expanded=False):
    apply_noise = st.toggle("Enable noise injection", value=True, key="apply_noise")
    noise_intensity = st.select_slider(
        "Noise intensity", ["Off", "Light", "Default", "Heavy"],
        value="Default", disabled=not apply_noise, key="noise_intensity"
    )

    st.divider()
    fmt_csv = st.checkbox("📄 CSV", value=True, key="fmt_csv")
    fmt_xlsx = st.checkbox("📊 XLSX", value=True, key="fmt_xlsx")
    fmt_jsonl = st.checkbox("📦 JSONL (RAG-ready)", value=True, key="fmt_jsonl")

if st.sidebar.button("🔍 Estimate Time & Memory", use_container_width=True):
    with st.spinner("Calibrating..."):
        est = estimate_resources(int(n_rows), int(seed), cfg)
    st.session_state["last_estimate"] = est
    st.session_state["last_estimate_n_rows"] = n_rows

if "last_estimate" in st.session_state:
    est = st.session_state["last_estimate"]
    est_n = st.session_state["last_estimate_n_rows"]
    st.sidebar.info(
        f"**For {est_n:,} rows:**\n\n"
        f"⏱️ ~{est['estimated_seconds']:.1f}s  ·  "
        f"💾 ~{est['estimated_mb']:.1f} MB\n\n"
        f"({est['rows_per_second']:.0f} rows/sec)"
    )

generate_clicked = st.sidebar.button(
    "🚀 Generate Dataset", type="primary", use_container_width=True
)

# ───────────────────────── HEADER ─────────────────────────
st.title("🚢 Supply Chain Incident Dataset Generator")
st.caption("Deterministic • Config-driven • RAG-ready synthetic data")

with st.expander("📋 Configuration Snapshot", expanded=False):
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Categories", len(cfg.category_names))
    c2.metric("Warehouses", len(cfg.warehouses))
    c3.metric("Suppliers", len(cfg.suppliers))
    c4.metric("Policies", len(cfg.policies))

st.divider()

# ───────────────────────── GENERATION (with live log panel) ─────────────────────────
if generate_clicked:
    progress_bar = st.progress(0, text="Initialising modules...")
    log_panel = st.empty()  # this placeholder is what makes logs "live"
    log_lines = []

    def log(msg: str):
        """Append a line and redraw the visible log panel immediately."""
        log_lines.append(msg)
        log_panel.code("\n".join(log_lines[-40:]), language="text")

    start_time = time.time()

    try:
        log(f"[{time.strftime('%H:%M:%S')}] Loading modules...")
        sampler = Sampler(cfg, seed=int(seed))
        date_engine = DateEngine(cfg)
        row_builder = RowBuilder(cfg, sampler, date_engine)
        noise_inj = NoiseInjector(cfg)
        validator = Validator(cfg)

        mult = _noise_multiplier(noise_intensity)
        noise_inj.typo_rate *= mult
        noise_inj.abbreviation_rate *= mult
        noise_inj.truncation_rate *= mult

        if cat_mode == "Equal weight (uniform)":
            sampler.cfg.category_weights = [1.0] * len(cfg.category_names)
            log("Category mode: equal weight (uniform)")
        else:
            log("Category mode: configured weights")

        log(f"Target: {n_rows:,} rows | seed={seed} | noise={apply_noise} ({noise_intensity})")

        rows = []
        update_every = max(1, n_rows // 50)  # ~50 log lines total, not 1 per row
        for i in range(n_rows):
            row = row_builder.build(i)
            if apply_noise and noise_intensity != "Off":
                for col in NOISE_COLUMNS:
                    if row.get(col):
                        row[col] = noise_inj.inject(row[col])
            rows.append(row)

            if (i + 1) % update_every == 0 or (i + 1) == n_rows:
                pct = (i + 1) / n_rows
                progress_bar.progress(pct, text=f"{i+1:,} / {n_rows:,} rows")
                log(f"[{time.strftime('%H:%M:%S')}] {i+1:,}/{n_rows:,} rows generated "
                    f"({pct:.0%})")

        elapsed = time.time() - start_time
        log(f"[{time.strftime('%H:%M:%S')}] Building DataFrame...")
        df = pd.DataFrame(rows)
        del rows

        log(f"[{time.strftime('%H:%M:%S')}] Running validation...")
        result = validator.validate(df)
        log(f"[{time.strftime('%H:%M:%S')}] {result.summary}")
        for err in result.errors:
            log(f"  ERROR: {err}")
        for warn in result.warnings:
            log(f"  WARNING: {warn}")

        log(f"[{time.strftime('%H:%M:%S')}] Done in {elapsed:.1f}s ✅")
        progress_bar.progress(1.0, text=f"✅ Done in {elapsed:.1f}s")

        st.session_state["df"] = df
        st.session_state["result"] = result
        st.session_state["elapsed"] = elapsed
        st.session_state["gen_n_rows"] = n_rows
        st.session_state["log_lines"] = log_lines

    except Exception as e:
        log(f"[{time.strftime('%H:%M:%S')}] ❌ FAILED: {e}")
        st.error(f"Generation failed: {e}")
        st.session_state["log_lines"] = log_lines
        st.stop()

# ───────────────────────── EMPTY STATE ─────────────────────────
if "df" not in st.session_state:
    st.info("👈 Use sidebar controls then click Generate Dataset.")
    st.stop()

# ───────────────────────── RESULTS ─────────────────────────
df = st.session_state["df"]
result = st.session_state["result"]
elapsed = st.session_state.get("elapsed", 0.0)

st.divider()
if result.passed:
    st.success(f"✅ Validation Passed | {elapsed:.1f}s")
else:
    st.error(f"❌ Validation Issues | {elapsed:.1f}s")

st.subheader(f"📊 Dataset Overview — {len(df):,} rows")
ambiguous_mask = df["root_cause"] == "Root cause under investigation."
m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("Total rows", f"{len(df):,}")
m2.metric("Categories", df["incident_category"].nunique())
m3.metric("Warehouses", df["warehouse"].nunique())
m4.metric("Suppliers", df["supplier_name"].nunique())
m5.metric("Ambiguous", f"{ambiguous_mask.sum():,}", f"{ambiguous_mask.mean():.1%}")

st.divider()

tab_charts, tab_table, tab_inspect, tab_export, tab_logs = st.tabs(
    ["📈 Analytics", "🔎 Browse & Filter", "🧾 Row Inspector", "⬇️ Downloads", "📜 Generation Log"]
)

# ── Analytics tab ──────────────────────────────────────────────────
with tab_charts:
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Category distribution**")
        st.bar_chart(df["incident_category"].value_counts())
    with c2:
        st.markdown("**Severity distribution**")
        sev_order = ["Low", "Medium", "High", "Critical"]
        st.bar_chart(df["severity"].value_counts().reindex(sev_order).fillna(0))

    c3, c4 = st.columns(2)
    with c3:
        st.markdown("**Region distribution**")
        st.bar_chart(df["region"].value_counts())
    with c4:
        st.markdown("**Resolution effectiveness**")
        st.bar_chart(df["resolution_effectiveness"].value_counts())

# ── Browse & Filter tab ─────────────────────────────────────────────
with tab_table:
    f1, f2, f3 = st.columns(3)
    cat_filter = f1.multiselect(
        "Category", sorted(df["incident_category"].unique()), key="cat_filter"
    )
    sev_filter = f2.multiselect(
        "Severity", ["Low", "Medium", "High", "Critical"], key="sev_filter"
    )
    search_text = f3.text_input("Search description", "", key="search_text")

    filtered = df.copy()
    if cat_filter:
        filtered = filtered[filtered["incident_category"].isin(cat_filter)]
    if sev_filter:
        filtered = filtered[filtered["severity"].isin(sev_filter)]
    if search_text:
        filtered = filtered[
            filtered["incident_description"].str.contains(search_text, case=False, na=False)
        ]

    st.caption(f"Showing {min(100, len(filtered)):,} of {len(filtered):,} matching rows")
    st.dataframe(filtered.head(100), use_container_width=True, height=420)

# ── Row Inspector tab ───────────────────────────────────────────────
with tab_inspect:
    selected_id = st.selectbox("Incident ID", df["incident_id"].tolist(), key="inspect_id")
    row = df[df["incident_id"] == selected_id].iloc[0]

    if row["root_cause"] == "Root cause under investigation.":
        st.warning("⚠️ Ambiguous/incomplete record (simulated real-world gap)")

    i1, i2, i3 = st.columns(3)
    i1.metric("Severity", row["severity"])
    i2.metric("Category", row["incident_category"])
    i3.metric("Effectiveness", row["resolution_effectiveness"])

    st.markdown("**📝 Description**")
    st.info(row["incident_description"])

    cL, cR = st.columns(2)
    with cL:
        st.markdown("**🔍 Root cause**")
        st.write(row["root_cause"])
        st.markdown("**🛠️ Corrective action**")
        st.write(row["corrective_action"])
    with cR:
        st.markdown("**✅ Resolution**")
        st.write(row["resolution_summary"])
        st.markdown("**📋 Policy**")
        st.write(row["policy_reference"])

    st.markdown("**🏭 Logistics context**")
    st.write(
        f"**Warehouse:** {row['warehouse']} · **Region:** {row['region']} · "
        f"**Country:** {row['country']} · **Mode:** {row['shipment_mode']} · "
        f"**Supplier:** {row['supplier_name']}"
    )

# ── Downloads tab — built in-memory, never re-reads from disk ──────
with tab_export:
    st.subheader("⬇️ Download Dataset")
    n_saved = st.session_state.get("gen_n_rows", len(df))
    cols = st.columns(3)

    csv_bytes = df.to_csv(index=False).encode("utf-8-sig")
    cols[0].download_button(
        f"📄 CSV · {len(csv_bytes)/1024:.0f} KB",
        data=csv_bytes,
        file_name=f"supply_chain_incidents_{n_saved}.csv",
        mime="text/csv",
        use_container_width=True,
    )

    xlsx_buffer = io.BytesIO()
    with pd.ExcelWriter(xlsx_buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Incidents")
    xlsx_bytes = xlsx_buffer.getvalue()
    cols[1].download_button(
        f"📊 XLSX · {len(xlsx_bytes)/1024:.0f} KB",
        data=xlsx_bytes,
        file_name=f"supply_chain_incidents_{n_saved}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
    )

    jsonl_lines = []
    for _, row in df.iterrows():
        record = {
            "id": row["incident_id"],
            "text": row["incident_description"],
            "metadata": {
                c: row[c] for c in df.columns
                if c not in ("incident_id", "incident_description")
            }
        }
        jsonl_lines.append(json.dumps(record, ensure_ascii=False))
    jsonl_bytes = "\n".join(jsonl_lines).encode("utf-8")
    cols[2].download_button(
        f"📦 JSONL · {len(jsonl_bytes)/1024:.0f} KB",
        data=jsonl_bytes,
        file_name=f"supply_chain_incidents_{n_saved}.jsonl",
        mime="application/jsonl",
        use_container_width=True,
    )

# ── Generation Log tab — shows the log captured during the run ─────
with tab_logs:
    st.subheader("📜 Last Generation Log")
    saved_log = st.session_state.get("log_lines", [])
    if saved_log:
        st.code("\n".join(saved_log), language="text")
    else:
        st.info("No log captured yet for this session.")

st.caption("For 500k+ rows, generation takes time — the log above updates live during the run.")