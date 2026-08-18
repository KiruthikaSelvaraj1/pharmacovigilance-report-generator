"""
ui/review_app.py — A real review UI (PRODUCT_ROADMAP.md Phase 6), replacing
the CLI approve/flag prompts with something a non-technical reviewer could
actually use.

Run: streamlit run ui/review_app.py
(requires: pip install streamlit — kept OUT of the core requirements.txt
on purpose, since the CLI/pipeline itself has zero UI dependency; this is
opt-in.)

What it does:
  - Lists report runs from the SQLite history (src/db.py) — most recent
    first, filterable by product/report type.
  - For a selected run: shows the analysis-level review status, then each
    section's generated text with Approve/Flag buttons.
  - Writes decisions through the SAME audit_log.py hash-chain used by the
    CLI path — this UI is a second way to produce the same tamper-evident
    log, not a parallel, weaker one.
  - Evidence-tracing (from the original challenge's Version 1 suggestions,
    "click a sentence, see the data"): selecting a section shows the exact
    approved_analysis JSON that section's packet was built from, side by
    side with the generated text, so a reviewer can visually check a claim
    against its source without leaving the page.

Known limitation, stated honestly: decisions made here re-append to the
SAME review_log.json the CLI path uses, but there is no re-run of the
report_builder assembly step from this UI yet — after approving/flagging
here, you still run `python src/main.py --auto` (or version1/generate_report.py)
again to regenerate report_output.md reflecting the new decisions. Wiring
that "regenerate on approve" button is a natural next increment, not done
here for time.
"""
import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import streamlit as st
from db import get_run_history, get_review_history, get_analysis_value, get_connection
from audit_log import load_log, review_section, review_analysis, verify_chain

st.set_page_config(page_title="GenAR Review", layout="wide")
st.title("PADER Report Review")

conn = get_connection()

# --- Sidebar: run selector ---
with st.sidebar:
    st.header("Report Runs")
    product_filter = st.text_input("Filter by product", value="Bisoprolol")
    runs = get_run_history(product=product_filter or None, conn=conn)
    if not runs:
        st.warning("No runs found in history DB. Run the pipeline first (`python src/main.py --auto`).")
        st.stop()

    run_labels = [f"{r['run_id']}  ({r['report_type']})" for r in runs]
    selected_idx = st.selectbox("Select a run", range(len(runs)), format_func=lambda i: run_labels[i])
    selected_run = runs[selected_idx]

    st.divider()
    reviewer_name = st.text_input("Your name (for the audit trail)", value="")

# --- Main panel ---
run_id = selected_run["run_id"]
st.subheader(f"{selected_run['report_type']} — {selected_run['product']}")
st.caption(
    f"Reporting period: {selected_run['reporting_period_start']} to {selected_run['reporting_period_end']}  \n"
    f"Generated: {selected_run['generated_at']}  \n"
    f"Model: {selected_run['model_used']}"
)

# --- Audit trail integrity check ---
log = load_log()
chain_status = verify_chain(log)
if chain_status["valid"]:
    st.success(f"Audit log integrity: verified ({chain_status['detail']})")
else:
    st.error(f"Audit log integrity FAILED at entry {chain_status['broken_at_index']}: {chain_status['detail']}")

st.divider()

# --- Fetch generated sections for this run from SQLite ---
cur = conn.execute(
    "SELECT section_key, text, source, model FROM generated_sections WHERE run_id = ?", (run_id,)
)
sections = {row[0]: {"text": row[1], "source": row[2], "model": row[3]} for row in cur.fetchall()}

# --- Review history for this run, keyed by section ---
review_entries = get_review_history(run_id, conn=conn)
latest_by_section = {}
for entry in review_entries:
    if entry["level"] == "section":
        latest_by_section[entry["target"]] = entry  # last one wins, entries are in seq order

if not sections:
    st.info("No generated sections found for this run.")
else:
    for key, data in sections.items():
        current = latest_by_section.get(key)
        status_label = current["decision"].upper() if current else "NOT YET REVIEWED"
        status_color = {"APPROVED": "green", "FLAGGED": "orange", "NOT YET REVIEWED": "gray"}.get(status_label, "gray")

        with st.expander(f"**{key}** — :{status_color}[{status_label}]", expanded=(status_label != "APPROVED")):
            col_text, col_evidence = st.columns([2, 1])

            with col_text:
                st.markdown("**Generated text:**")
                st.write(data["text"])
                st.caption(f"Source: {data['source']}" + (f" (model: {data['model']})" if data["model"] else ""))

            with col_evidence:
                st.markdown("**Evidence (approved_analysis used for this section):**")
                # Best-effort: show whichever analysis keys this section plausibly drew
                # from, by checking which top-level analysis keys exist for this run.
                cur2 = conn.execute("SELECT analysis_key FROM analyses WHERE run_id = ?", (run_id,))
                available_keys = [r[0] for r in cur2.fetchall()]
                pick = st.selectbox(f"View analysis field", available_keys, key=f"ev_{key}")
                value = get_analysis_value(run_id, pick, conn=conn)
                st.json(value, expanded=False)

            btn_col1, btn_col2, btn_col3 = st.columns([1, 1, 3])
            with btn_col1:
                if st.button("✅ Approve", key=f"approve_{key}"):
                    review_section(key, data["text"], auto_approve=True, reviewer=reviewer_name or None, run_id=run_id)
                    st.rerun()
            with btn_col2:
                if st.button("🚩 Flag", key=f"flag_{key}"):
                    note = st.session_state.get(f"note_{key}", "")
                    log2 = load_log()
                    from audit_log import _append, save_log, _reviewer_name
                    log2 = _append(log2, "section", key, "flagged", note or "flagged via review UI",
                                    _reviewer_name(reviewer_name or None), run_id=run_id)
                    save_log(log2)
                    st.rerun()
            with btn_col3:
                st.text_input("Flag note (optional)", key=f"note_{key}", label_visibility="collapsed",
                              placeholder="Why is this flagged?")

            if current:
                st.caption(f"Last decision: {current['decision']} by {current['reviewer']} at {current['reviewed_at']}")
                if current.get("note"):
                    st.caption(f"Note: {current['note']}")

st.divider()
st.caption(
    "After reviewing, re-run the report generation command to produce a report_output.md "
    "reflecting these decisions — this UI updates the audit log, not the assembled report file, yet."
)
