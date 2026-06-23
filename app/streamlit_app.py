"""
app/streamlit_app.py
─────────────────────────────────────────────────────────────────────
Synthetic Supply Chain Incident Dataset Generator — Streamlit UI
─────────────────────────────────────────────────────────────────────
Deterministic, config-driven synthetic data generator with full
UI control over row count, noise injection, category distribution,
and export format. No LLM calls — every value is sampled from
pre-defined pools per config/distributions.yaml.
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
from exporters.csv_exporter import export_csv
from exporters.xlsx_exporter import export_xlsx
from exporters.jsonl_exporter import export_jsonl


# ─────────────────────────────────────────────────────────────────
# PAGE CONFIG
# ─────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Supply Chain Incident Generator",
    page_icon="🚢",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
    .metric-card {
        background-color: rgba(128,128,128,0.08);
        border-radius: 10px;
        padding: 14px 18px;
        border: 1px solid rgba(128,128,128,0.15);
    }
    .stTabs [data-baseweb="tab-list"] { gap: 6px; }
    .stTabs [data-baseweb="tab"] {
        border-radius: 8px 8px 0 0;
        padding: 8px 16px;
    }
    div[data-testid="stExpander"] {
        border-radius: 10px;
        border: 1px solid rgba(128,128,128,0.15);
    }
</style>
""", unsafe_allow_html=True)


@st.cache_data
def get_config():
    """Load config once and cache it. Reruns won't re-parse YAML."""
    return load_config()


cfg = get_config()

NOISE_COLUMNS = [
    "incident_description", "root_cause",
    "resolution_summary", "corrective_action",
]


def estimate_resources(cfg, n_rows: int, seed: int = 42, calibration_size: int = 200) -> dict:
    """
    Run a small calibration batch to estimate time and memory
    for a full n_rows generation, without actually running it.
    """
    calib_sampler = Sampler(cfg, seed=seed)
    calib_dates   = DateEngine(cfg)
    calib_builder = RowBuilder(cfg, calib_sampler, calib_dates)

    start = time.time()
    sample_n = min(calibration_size, n_rows)
    calib_rows = [calib_builder.build(i) for i in range(sample_n)]
    elapsed = time.time() - start

    rows_per_second = sample_n / elapsed if elapsed > 0 else 1000

    sample_bytes = sum(sys.getsizeof(str(row)) for row in calib_rows)
    bytes_per_row = sample_bytes / sample_n
    estimated_mb = (bytes_per_row * n_rows) / (1024 * 1024)
    estimated_seconds = n_rows / rows_per_second

    return {
        "estimated_seconds": estimated_seconds,
        "estimated_mb": estimated_mb,
        "rows_per_second": rows_per_second,
    }


def _noise_multiplier(label: str) -> float:
    return {"Off": 0.0, "Light": 0.5, "Default": 1.0, "Heavy": 2.0}[label]


# ─────────────────────────────────────────────────────────────────
# SIDEBAR — Organised into tabs
# ─────────────────────────────────────────────────────────────────
st.sidebar.markdown("## 🚢 Generator Controls")
st.sidebar.caption("Configure your dataset, then generate below.")

tab_gen, tab_out, tab_adv = st.sidebar.tabs(["📦 Generate", "💾 Output", "🎛️ Advanced"])

with tab_gen:
    st.markdown("**Number of rows**")
    use_custom_n = st.toggle("Enter custom row count", value=False, key="use_custom_n")

    if use_custom_n:
        n_rows = st.number_input(
            "Exact row count",
            min_value=100,
            max_value=5_000_000,
            value=st.session_state.get("custom_n_rows", 20_000),
            step=1000,
            key="custom_n_rows",
            help="No upper cap besides system memory/time. "
                 "Above ~500K rows, expect multi-minute generation."
        )
    else:
        n_rows = st.slider(
            "Number of rows",
            min_value=100, max_value=100_000,
            value=st.session_state.get("slider_n_rows", 1_000),
            step=100,
            key="slider_n_rows",
            help="Drag for quick selection, or toggle 'custom' above for exact/larger values"
        )

    st.caption(f"≈ {n_rows * 4 / 1000:.0f} KB raw text volume (rough estimate)")

    seed = st.number_input(
        "Random seed",
        min_value=0, max_value=9999, value=42,
        key="seed_input",
        help="Same seed = identical dataset on every run (reproducibility)"
    )

    st.divider()
    st.markdown("**Category mix**")
    cat_mode = st.radio(
        "How should categories be distributed?",
        ["Use configured weights", "Equal weight (uniform)"],
        key="cat_mode",
        help="Configured weights come from distributions.yaml. "
             "Equal weight ignores those and gives every category the same chance."
    )

with tab_out:
    st.markdown("**Export formats**")
    fmt_csv   = st.checkbox("📄 CSV",   value=True, key="fmt_csv")
    fmt_xlsx  = st.checkbox("📊 XLSX",  value=True, key="fmt_xlsx")
    fmt_jsonl = st.checkbox("📦 JSONL (RAG-ready)", value=True, key="fmt_jsonl")

    st.divider()
    st.markdown("**Preview table size**")
    preview_rows = st.select_slider(
        "Rows shown in preview",
        options=[25, 50, 100, 250, 500],
        value=100,
        key="preview_rows"
    )

with tab_adv:
    st.markdown("**Noise injection**")
    apply_noise = st.toggle(
        "Enable noise injection",
        value=True,
        key="apply_noise",
        help="Adds typos, abbreviations, and truncations to simulate "
             "real-world messy enterprise text."
    )

    noise_intensity = st.select_slider(
        "Noise intensity",
        options=["Off", "Light", "Default", "Heavy"],
        value="Default",
        disabled=not apply_noise,
        key="noise_intensity",
        help="Light = fewer typos/abbreviations. Heavy = more aggressive noise."
    )

    st.caption(
        "Light ≈ half the configured rate · "
        "Default = distributions.yaml rate · "
        "Heavy ≈ double the configured rate"
    )

    st.divider()
    st.markdown("**Ambiguous rows**")
    show_ambiguous_info = st.checkbox(
        "Highlight ambiguous rows in preview", value=True,
        key="show_ambiguous_info",
        help="Ambiguous rows simulate incomplete real-world reports "
             "(~5% of dataset by default)."
    )


# ─────────────────────────────────────────────────────────────────
# GENERATE BUTTON + RESOURCE-ESTIMATE CONFIRMATION FLOW
# ─────────────────────────────────────────────────────────────────
WARN_ROWS_THRESHOLD = 30_000

if "pending_confirmation" not in st.session_state:
    st.session_state["pending_confirmation"] = False
if "resource_estimate" not in st.session_state:
    st.session_state["resource_estimate"] = None

initial_click = st.sidebar.button(
    "🚀 Generate Dataset", type="primary", use_container_width=True
)

generate_clicked = False

if initial_click:
    if n_rows >= WARN_ROWS_THRESHOLD and not st.session_state["pending_confirmation"]:
        with st.spinner(f"Estimating resources for {n_rows:,} rows..."):
            estimate = estimate_resources(cfg, n_rows, seed=int(seed))
        st.session_state["resource_estimate"] = estimate
        st.session_state["pending_confirmation"] = True
        st.rerun()
    elif n_rows < WARN_ROWS_THRESHOLD:
        generate_clicked = True

if st.session_state["pending_confirmation"]:
    est = st.session_state["resource_estimate"]
    st.warning(
        f"⚠️ **Large generation requested: {n_rows:,} rows**\n\n"
        f"- Estimated time: **{est['estimated_seconds']:.0f} seconds** "
        f"(~{est['estimated_seconds']/60:.1f} minutes)\n"
        f"- Estimated memory: **{est['estimated_mb']:.0f} MB**\n"
        f"- Estimated speed: ~{est['rows_per_second']:.0f} rows/second on this machine\n\n"
        f"This may freeze the browser tab or slow down your machine "
        f"during generation. Do you want to proceed?"
    )
    col_confirm, col_cancel = st.columns(2)
    with col_confirm:
        if st.button("✅ Yes, proceed anyway", use_container_width=True, key="confirm_proceed"):
            generate_clicked = True
            st.session_state["pending_confirmation"] = False
    with col_cancel:
        if st.button("❌ Cancel", use_container_width=True, key="confirm_cancel"):
            st.session_state["pending_confirmation"] = False
            st.session_state["resource_estimate"] = None
            st.rerun()


# ─────────────────────────────────────────────────────────────────
# MAIN HEADER
# ─────────────────────────────────────────────────────────────────
st.title("🚢 Supply Chain Incident Dataset Generator")
st.caption(
    "Deterministic, config-driven synthetic data — reproducible, "
    "noise-controllable, and optimised for NLP, RAG, embeddings, and "
    "vector search pipelines."
)

with st.expander("🔍 Configuration snapshot — what's loaded right now", expanded=False):
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Categories", len(cfg.category_names))
    c2.metric("Warehouses", len(cfg.warehouses))
    c3.metric("Suppliers", len(cfg.suppliers))
    c4.metric("Policies", len(cfg.policies))

    st.markdown("**Sample categories**")
    st.write(", ".join(cfg.category_names[:8]) + " ...")

    st.markdown("**Sample warehouses**")
    st.write(", ".join(list(cfg.warehouses.keys())[:5]) + " ...")

    st.markdown("**Severity weights (from distributions.yaml)**")
    st.write(cfg.distributions.get("severity", {}))

st.divider()


# ─────────────────────────────────────────────────────────────────
# GENERATION LOGIC
# ─────────────────────────────────────────────────────────────────
if generate_clicked:

    progress_bar = st.progress(0, text="Initialising modules...")
    status_text = st.empty()
    start_time = time.time()

    try:
        sampler     = Sampler(cfg, seed=int(seed))
        date_engine = DateEngine(cfg)
        row_builder = RowBuilder(cfg, sampler, date_engine)
        noise_inj   = NoiseInjector(cfg)
        validator   = Validator(cfg)

        multiplier = _noise_multiplier(noise_intensity)
        noise_inj.typo_rate         *= multiplier
        noise_inj.abbreviation_rate *= multiplier
        noise_inj.truncation_rate   *= multiplier

        if cat_mode == "Equal weight (uniform)":
            sampler.cfg.category_weights = [1.0] * len(cfg.category_names)

        rows = []
        update_every = max(1, n_rows // 100)
        for i in range(n_rows):
            row = row_builder.build(i)
            if apply_noise and noise_intensity != "Off":
                for col in NOISE_COLUMNS:
                    if col in row and row[col]:
                        row[col] = noise_inj.inject(row[col])
            rows.append(row)

            if (i + 1) % update_every == 0 or (i + 1) == n_rows:
                pct = (i + 1) / n_rows
                progress_bar.progress(
                    pct, text=f"Generating... {i + 1:,}/{n_rows:,} rows"
                )

        elapsed = time.time() - start_time
        progress_bar.progress(1.0, text=f"Done in {elapsed:.1f}s")

        df = pd.DataFrame(rows)

        status_text.info("Running validation...")
        result = validator.validate(df)
        status_text.empty()

        st.session_state["df"] = df
        st.session_state["result"] = result
        st.session_state["elapsed"] = elapsed
        st.session_state["gen_seed"] = seed
        st.session_state["gen_n_rows"] = n_rows

    except Exception as e:
        st.error(f"Generation failed: {e}")
        raise


# ─────────────────────────────────────────────────────────────────
# EMPTY STATE
# ─────────────────────────────────────────────────────────────────
if "df" not in st.session_state:
    st.info(
        "👈 Configure your dataset in the sidebar, then click "
        "**🚀 Generate Dataset** to begin.\n\n"
        "- **Generate** tab: row count, seed, category distribution\n"
        "- **Output** tab: file formats, preview size\n"
        "- **Advanced** tab: noise intensity, ambiguous row highlighting"
    )
    st.stop()


# ─────────────────────────────────────────────────────────────────
# RESULTS
# ─────────────────────────────────────────────────────────────────
df       = st.session_state["df"]
result   = st.session_state["result"]
elapsed  = st.session_state.get("elapsed", 0.0)

st.divider()

if result.passed:
    st.success(f"✅ {result.summary}  ·  generated in {elapsed:.1f}s")
else:
    st.error(f"❌ {result.summary}  ·  generated in {elapsed:.1f}s")

if result.errors or result.warnings:
    with st.expander(
        f"Validation details — {len(result.errors)} errors, "
        f"{len(result.warnings)} warnings",
        expanded=not result.passed
    ):
        for err in result.errors:
            st.error(f"🛑 {err}")
        for warn in result.warnings:
            st.warning(f"⚠️ {warn}")

st.subheader(f"📊 Dataset Overview — {len(df):,} rows")

ambiguous_mask = df["root_cause"] == "Root cause under investigation."
m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("Total rows", f"{len(df):,}")
m2.metric("Categories used", df["incident_category"].nunique())
m3.metric("Warehouses used", df["warehouse"].nunique())
m4.metric("Suppliers used", df["supplier_name"].nunique())
m5.metric("Ambiguous rows", f"{ambiguous_mask.sum():,}",
          f"{ambiguous_mask.mean():.1%} of total")

st.divider()

tab_charts, tab_table, tab_inspect, tab_compare = st.tabs(
    ["📈 Distributions", "🔎 Browse & Filter", "🧾 Row Inspector", "🔬 Noise Comparison"]
)

with tab_charts:
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Category distribution**")
        st.bar_chart(df["incident_category"].value_counts(), color="#4C9AFF")
    with c2:
        st.markdown("**Severity distribution**")
        sev_order = ["Low", "Medium", "High", "Critical"]
        sev_counts = df["severity"].value_counts().reindex(sev_order).fillna(0)
        st.bar_chart(sev_counts, color="#FF6B6B")

    c3, c4 = st.columns(2)
    with c3:
        st.markdown("**Region distribution**")
        st.bar_chart(df["region"].value_counts(), color="#51CF66")
    with c4:
        st.markdown("**Resolution effectiveness**")
        st.bar_chart(df["resolution_effectiveness"].value_counts(), color="#CC5DE8")

    st.markdown("**Created date volume over time**")
    daily = df.copy()
    daily["created_date"] = pd.to_datetime(daily["created_date"])
    daily_counts = daily.groupby(daily["created_date"].dt.to_period("M")).size()
    daily_counts.index = daily_counts.index.astype(str)
    st.area_chart(daily_counts, color="#FFA94D")

with tab_table:
    f1, f2, f3 = st.columns(3)
    with f1:
        cat_filter = st.multiselect(
            "Filter by category",
            options=sorted(df["incident_category"].unique()),
            key="cat_filter"
        )
    with f2:
        sev_filter = st.multiselect(
            "Filter by severity",
            options=["Low", "Medium", "High", "Critical"],
            key="sev_filter"
        )
    with f3:
        search_text = st.text_input("Search in description", "", key="search_text")

    filtered = df.copy()
    if cat_filter:
        filtered = filtered[filtered["incident_category"].isin(cat_filter)]
    if sev_filter:
        filtered = filtered[filtered["severity"].isin(sev_filter)]
    if search_text:
        filtered = filtered[
            filtered["incident_description"].str.contains(search_text, case=False, na=False)
        ]

    st.caption(f"Showing {min(preview_rows, len(filtered)):,} of {len(filtered):,} matching rows")

    display_df = filtered.head(preview_rows)
    if show_ambiguous_info:
        def _highlight_ambiguous(row):
            is_amb = row["root_cause"] == "Root cause under investigation."
            return ["background-color: rgba(255,200,0,0.15)" if is_amb else "" for _ in row]
        st.dataframe(
            display_df.style.apply(_highlight_ambiguous, axis=1),
            use_container_width=True,
            height=420,
        )
    else:
        st.dataframe(display_df, use_container_width=True, height=420)

with tab_inspect:
    st.caption("Pick any incident to see every field laid out in full.")
    selected_id = st.selectbox(
        "Incident ID", options=df["incident_id"].tolist(), key="inspect_id"
    )
    row = df[df["incident_id"] == selected_id].iloc[0]

    is_ambiguous = row["root_cause"] == "Root cause under investigation."
    if is_ambiguous:
        st.warning("⚠️ This is an ambiguous/incomplete record (simulated real-world gap)")

    i1, i2, i3, i4 = st.columns(4)
    i1.metric("Severity", row["severity"])
    i2.metric("Category", row["incident_category"])
    i3.metric("Effectiveness", row["resolution_effectiveness"])
    i4.metric("Created → Resolved", f"{row['created_date']} → {row['resolved_date']}")

    st.markdown("**📝 Description**")
    st.info(row["incident_description"])

    cL, cR = st.columns(2)
    with cL:
        st.markdown("**🔍 Root cause**")
        st.write(row["root_cause"])
        st.markdown("**🛠️ Corrective action**")
        st.write(row["corrective_action"])
    with cR:
        st.markdown("**✅ Resolution summary**")
        st.write(row["resolution_summary"])
        st.markdown("**📋 Policy reference**")
        st.write(row["policy_reference"])

    st.markdown("**🏭 Logistics context**")
    st.write(
        f"**Warehouse:** {row['warehouse']}  ·  "
        f"**Region:** {row['region']}  ·  "
        f"**Country:** {row['country']}  ·  "
        f"**Shipment mode:** {row['shipment_mode']}  ·  "
        f"**Supplier:** {row['supplier_name']}"
    )

with tab_compare:
    st.caption(
        "Regenerates a small clean sample with the same seed and "
        "compares it against the noised version in your dataset."
    )
    if st.button("Generate clean comparison sample", key="compare_btn"):
        clean_sampler = Sampler(cfg, seed=int(st.session_state["gen_seed"]))
        clean_dates   = DateEngine(cfg)
        clean_builder = RowBuilder(cfg, clean_sampler, clean_dates)
        n_compare = min(10, len(df))
        clean_rows = [clean_builder.build(i) for i in range(n_compare)]
        clean_df = pd.DataFrame(clean_rows)

        for i in range(n_compare):
            st.markdown(f"**Row {i + 1}**")
            cc1, cc2 = st.columns(2)
            cc1.markdown("*Clean (pre-noise)*")
            cc1.code(clean_df.iloc[i]["incident_description"], language=None)
            cc2.markdown("*In dataset (post-noise, if enabled)*")
            cc2.code(df.iloc[i]["incident_description"], language=None)
            st.divider()

st.divider()


# ─────────────────────────────────────────────────────────────────
# DOWNLOADS
# ─────────────────────────────────────────────────────────────────
st.subheader("⬇️ Download dataset")

dl_cols = st.columns(3)
n_rows_saved = st.session_state.get("gen_n_rows", len(df))

if fmt_csv:
    csv_buffer = io.StringIO()
    df.to_csv(csv_buffer, index=False, encoding="utf-8")
    # utf-8-sig prepends a BOM so Excel correctly detects UTF-8
    # instead of defaulting to Windows-1252 and mangling special
    # characters like em dashes, curly quotes, etc.
    csv_bytes = csv_buffer.getvalue().encode("utf-8-sig")
    dl_cols[0].download_button(
        label=f"📄 Download CSV  ·  {len(csv_bytes)/1024:.0f} KB",
        data=csv_bytes,
        file_name=f"supply_chain_incidents_{n_rows_saved}.csv",
        mime="text/csv",
        use_container_width=True,
    )

if fmt_xlsx:
    xlsx_buffer = io.BytesIO()
    with pd.ExcelWriter(xlsx_buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Incidents")
    xlsx_bytes = xlsx_buffer.getvalue()
    dl_cols[1].download_button(
        label=f"📊 Download XLSX  ·  {len(xlsx_bytes)/1024:.0f} KB",
        data=xlsx_bytes,
        file_name=f"supply_chain_incidents_{n_rows_saved}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
    )

if fmt_jsonl:
    lines = []
    for _, row in df.iterrows():
        record = {
            "id": row["incident_id"],
            "text": row["incident_description"],
            "metadata": {
                c: row[c] for c in df.columns
                if c not in ["incident_id", "incident_description"]
            }
        }
        lines.append(json.dumps(record, ensure_ascii=False))
    jsonl_bytes = "\n".join(lines).encode("utf-8")
    dl_cols[2].download_button(
        label=f"📦 Download JSONL  ·  {len(jsonl_bytes)/1024:.0f} KB",
        data=jsonl_bytes,
        file_name=f"supply_chain_incidents_{n_rows_saved}.jsonl",
        mime="application/jsonl",
        use_container_width=True,
    )

st.caption(
    "JSONL format is structured as `{id, text, metadata}` — ready for "
    "direct ingestion into ChromaDB, Pinecone, FAISS, or LangChain "
    "document loaders."
)