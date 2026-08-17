"""
version1/generate_report.py — Same v0 code, driven by report_types.json
instead of a hardcoded section list.

This is the "how much of Version 0 survives a new report type unmodified"
answer made concrete: parse.py, analyze.py, context_builder.py, llm.py,
human_review.py and report_builder.py are imported UNCHANGED from src/.
Only the section list + ordering is now data (report_types.json) instead of
the hardcoded ALL_SECTION_BUILDERS iteration in src/main.py.

Run: python version1/generate_report.py PADER
     python version1/generate_report.py PSUR_LITE

What this deliberately does NOT solve (see README "Known limitations" and
the Version 1 write-up): different report types eventually need DIFFERENT
analyses (e.g. a PSUR benefit-risk section needs exposure/denominator data
this dataset doesn't have), different section-specific prompt instructions
per report type (currently context_builder.py's instructions are PADER-
flavored even when reused for PSUR_LITE), and a real analysis-registry
lookup instead of the `analyses_required` list being descriptive-only. The
skeleton here shows the shape of that extension, not the finished version.
"""
import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from parse import load_all
from analyze import run_all, case_index as build_case_index, OUT_DIR
from context_builder import SYSTEM_INSTRUCTION, ALL_SECTION_BUILDERS
from llm import call_llm
from human_review import review_analysis, review_section, load_log
from report_builder import build_report

REPORT_TYPES_PATH = Path(__file__).resolve().parent / "report_types.json"

PRODUCT_META = {"product": "Bisoprolol", "application_number": "B-1"}
ACTIONS_DATA = []


def generate(report_type: str, auto: bool = True):
    config = json.loads(REPORT_TYPES_PATH.read_text())
    if report_type not in config:
        raise ValueError(f"Unknown report type '{report_type}'. Options: {list(config.keys())}")
    spec = config[report_type]
    print(f"Report type: {report_type} — {spec['description']}")

    raw, case_df, reaction_df = load_all()
    case_df.attrs["raw_row_count"] = len(raw)
    analysis = run_all()
    idx = build_case_index(case_df, reaction_df)

    review_analysis(analysis, auto_approve=auto)

    generated = {}
    for section in spec["sections"]:
        key = section["key"]
        if key == "case_index":
            continue  # rendered directly by report_builder, not an LLM section
        builder = ALL_SECTION_BUILDERS.get(key)
        if builder is None:
            print(f"  [{key}] SKIPPED — no packet builder registered for this section key yet")
            continue
        if key == "reporting_period":
            packet = builder(analysis, PRODUCT_META)
        elif key == "history_of_actions":
            packet = builder(ACTIONS_DATA)
        else:
            packet = builder(analysis)
        result = call_llm(SYSTEM_INSTRUCTION, packet)
        generated[key] = result
        review_section(key, result["text"], auto_approve=auto)
        print(f"  [{key}] generated via: {result['source']}")

    review_log = load_log()
    from llm import PROVIDER
    run_meta = {"model_used": f"template fallback (no {PROVIDER.upper()}_API_KEY set, provider={PROVIDER})"}
    section_keys = [s["key"] for s in spec["sections"] if s["key"] != "case_index"]
    report = build_report(generated, review_log, analysis, idx, PRODUCT_META, run_meta,
                           section_keys=section_keys,
                           report_title=f"{report_type} — Bisoprolol Safety Report")

    out_path = OUT_DIR / f"report_output_{report_type}.md"
    out_path.write_text(report)
    print(f"\nWritten: {out_path}")


if __name__ == "__main__":
    rt = sys.argv[1] if len(sys.argv) > 1 else "PADER"
    generate(rt)
