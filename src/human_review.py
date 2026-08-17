"""
human_review.py — The approve/flag gate between generation and "final".

Design choice: review happens at TWO levels, because they fail differently:
  1. Analysis-level: does the human agree the numbers Python computed are the
     right numbers (right dedup logic, right date window, right field
     mapping)? This is checked once per report run, before any LLM call, on
     analysis.json.
  2. Section-level: does the human agree the generated prose is an accurate,
     appropriately-scoped rendering of the (already-approved) numbers? This
     is checked once per section, after generation.

Nothing marked "flagged" is included in report_builder's final assembly —
flagged sections are rendered as an explicit placeholder so the gap is visible
rather than silently dropped. This is a CLI approve/flag loop; a real
deployment would swap this for a review UI writing to the same review_log
schema.
"""
import json
from pathlib import Path
from datetime import datetime, timezone

REVIEW_LOG_PATH = Path(__file__).resolve().parent.parent / "output" / "review_log.json"


def load_log():
    if REVIEW_LOG_PATH.exists():
        return json.loads(REVIEW_LOG_PATH.read_text())
    return {"analysis_review": None, "section_reviews": {}}


def save_log(log):
    REVIEW_LOG_PATH.write_text(json.dumps(log, indent=2, default=str))


def review_analysis(analysis: dict, auto_approve: bool = False) -> bool:
    log = load_log()
    if auto_approve:
        decision = "approved"
        note = "auto-approved (--auto flag; see README for what a real reviewer would check)"
    else:
        print("\n=== ANALYSIS REVIEW ===")
        print(json.dumps(analysis["case_volume"], indent=2))
        ans = input("Approve these top-line numbers as computed? [y/N/notes]: ").strip()
        decision = "approved" if ans.lower().startswith("y") else "flagged"
        note = ans if not ans.lower().startswith("y") else ""
    log["analysis_review"] = {
        "decision": decision,
        "note": note,
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
    }
    save_log(log)
    return decision == "approved"


def review_section(section_name: str, text: str, auto_approve: bool = False) -> bool:
    log = load_log()
    if auto_approve:
        decision = "approved"
        note = "auto-approved (--auto flag; see README for what a real reviewer would check)"
    else:
        print(f"\n=== SECTION REVIEW: {section_name} ===")
        print(text)
        ans = input("Approve this section for the final report? [y/N/notes]: ").strip()
        decision = "approved" if ans.lower().startswith("y") else "flagged"
        note = ans if not ans.lower().startswith("y") else ""
    log["section_reviews"][section_name] = {
        "decision": decision,
        "note": note,
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
    }
    save_log(log)
    return decision == "approved"
