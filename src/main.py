"""
main.py — Orchestrates the full pipeline:

  raw data -> parse/validate -> deterministic analysis -> [human review gate] ->
  per-section context packets -> LLM (or fallback) generation ->
  [human review gate] -> report assembly -> report_output.md

Run: python src/main.py [--auto]
  --auto  skip interactive review prompts and auto-approve everything
          (useful for CI / non-interactive demo runs; a real deployment
          would replace the CLI prompts with a review UI, not remove the gate)
"""
import sys
import json
import csv
from pathlib import Path
from datetime import datetime, timezone

from parse import load_all
from analyze import run_all, case_index as build_case_index, OUT_DIR
from context_builder import SYSTEM_INSTRUCTION, ALL_SECTION_BUILDERS
from llm import call_llm
from audit_log import review_analysis, review_section, load_log, entries_for_run
from report_builder import build_report

PRODUCT_META = {
    "product": "Bisoprolol",
    "application_number": "B-1",
    "report_type": "PADER",
}

# No history-of-actions data was supplied with this dataset (per
# PADER_Starter_Guide.md Appendix B) — this stays an empty list, not a guess.
ACTIONS_DATA = []


def main():
    auto = "--auto" in sys.argv
    run_id = f"PADER_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"

    print("Step 1/6: Loading and parsing dataset...")
    raw, case_df, reaction_df = load_all()
    print(f"  {len(raw)} raw rows -> {len(case_df)} unique cases, {len(reaction_df)} reaction mentions")

    print("Step 2/6: Running deterministic analysis...")
    case_df.attrs["raw_row_count"] = len(raw)
    analysis = run_all()
    (OUT_DIR / "analysis.json").write_text(json.dumps(analysis, indent=2, default=str))

    idx = build_case_index(case_df, reaction_df)
    (OUT_DIR / "case_index.json").write_text(json.dumps(idx, indent=2, default=str))
    with open(OUT_DIR / "case_index.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(idx[0].keys()))
        writer.writeheader()
        writer.writerows(idx)

    print("Step 3/6: Human review gate — analysis...")
    approved = review_analysis(analysis, auto_approve=auto, run_id=run_id)
    if not approved:
        print("  Analysis flagged for correction. Halting before generation. See output/review_log.json.")
        return

    print("Step 4/6: Building context packets and generating sections...")
    generated = {}
    for key, builder in ALL_SECTION_BUILDERS.items():
        if key == "reporting_period":
            packet = builder(analysis, PRODUCT_META)
        elif key == "history_of_actions":
            packet = builder(ACTIONS_DATA)
        else:
            packet = builder(analysis)
        result = call_llm(SYSTEM_INSTRUCTION, packet)
        generated[key] = result
        print(f"  [{key}] generated via: {result['source']}")

    (OUT_DIR / "generated_sections.json").write_text(json.dumps(generated, indent=2, default=str))
    used_models = {r["source"] for r in generated.values()}
    from llm import PROVIDER
    run_meta = {
        "model_used": next((r["model"] for r in generated.values() if r.get("model")), None)
        or f"template fallback (no {PROVIDER.upper()}_API_KEY set, provider={PROVIDER})",
        "generation_sources": list(used_models),
    }
    (OUT_DIR / "run_meta.json").write_text(json.dumps(run_meta, indent=2))

    print("Step 5/6: Human review gate — generated sections...")
    for key in generated:
        review_section(key, generated[key]["text"], auto_approve=auto, run_id=run_id)

    print("Step 6/6: Assembling final report...")
    review_log = load_log()
    report = build_report(generated, review_log, analysis, idx, PRODUCT_META, run_meta, run_id=run_id)
    (OUT_DIR / "report_output.md").write_text(report)

    try:
        from db import save_run
        db_run_id = save_run(
            report_type="PADER",
            product=PRODUCT_META["product"],
            analysis=analysis,
            generated_sections=generated,
            review_log={"entries": entries_for_run(review_log, run_id)},
            model_used=run_meta["model_used"],
        )
        print(f"Saved to history DB: {db_run_id}")
    except Exception as e:
        print(f"  (DB save skipped: {e})")

    print(f"\nDone. Report: {OUT_DIR/'report_output.md'}")
    print(f"Analysis: {OUT_DIR/'analysis.json'}")
    print(f"Case index: {OUT_DIR/'case_index.csv'}")
    print(f"Review log: {OUT_DIR/'review_log.json'}")


if __name__ == "__main__":
    main()
