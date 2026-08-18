"""
audit_log.py — Hash-chained, append-only review log (PRODUCT_ROADMAP.md
Phase 4).

What this actually gives you: each entry's hash is computed over its own
content PLUS the previous entry's hash, so entries form a chain — like a
minimal blockchain without the distributed part. If any past entry is
edited after the fact (a decision changed from "flagged" to "approved" to
cover something up, a timestamp backdated), every hash from that point
forward stops matching, and `verify_chain()` detects exactly where the
chain breaks.

What this does NOT give you, honestly (see PRODUCT_ROADMAP.md): real 21 CFR
Part 11 compliance needs validated software, electronic signature
regulations (21 CFR Part 11 Subpart C), and formal QA sign-off — none of
which a solo project can self-certify. This is genuinely tamper-EVIDENT
(you can prove after the fact that no entry was silently altered), which is
most of the technical value, without being formally Part-11 VALIDATED.

Reviewer identity: a plain string for now (env var GENAR_REVIEWER_NAME, or
an explicit `reviewer` argument), not a real auth system — see
PRODUCT_ROADMAP.md for why that's a deliberate scope boundary, not an
oversight.
"""
import os
import json
import hashlib
from pathlib import Path
from datetime import datetime, timezone

LOG_PATH = Path(__file__).resolve().parent.parent / "output" / "review_log.json"

GENESIS_HASH = "0" * 64  # the hash "before" the first entry


def _hash_entry(entry: dict, prev_hash: str) -> str:
    """Deterministic hash over entry content + the previous entry's hash.
    sort_keys=True so the same logical entry always hashes the same way
    regardless of dict insertion order."""
    payload = json.dumps(entry, sort_keys=True, default=str) + prev_hash
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_log() -> dict:
    if LOG_PATH.exists():
        return json.loads(LOG_PATH.read_text())
    return {"entries": []}


def save_log(log: dict):
    LOG_PATH.parent.mkdir(exist_ok=True)
    LOG_PATH.write_text(json.dumps(log, indent=2, default=str))


def _reviewer_name(explicit: str = None) -> str:
    return explicit or os.environ.get("GENAR_REVIEWER_NAME", "unspecified_reviewer")


def _append(log: dict, level: str, target: str, decision: str, note: str, reviewer: str, run_id: str = None) -> dict:
    prev_hash = log["entries"][-1]["entry_hash"] if log["entries"] else GENESIS_HASH
    entry_content = {
        "run_id": run_id,             # which generation run this decision belongs to (None = unattributed, legacy)
        "level": level,               # "analysis" | "section"
        "target": target,             # e.g. "analysis" or a section key
        "decision": decision,         # "approved" | "flagged"
        "note": note,
        "reviewer": reviewer,
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
        "prev_hash": prev_hash,
    }
    entry_hash = _hash_entry(entry_content, prev_hash)
    entry = {**entry_content, "entry_hash": entry_hash}
    log["entries"].append(entry)
    return log


def verify_chain(log: dict = None) -> dict:
    """Recomputes every entry's hash from its stored content and checks it
    against the stored entry_hash and against the next entry's prev_hash.
    Returns {'valid': bool, 'broken_at_index': int|None, 'detail': str}."""
    log = log or load_log()
    prev_hash = GENESIS_HASH
    for i, entry in enumerate(log["entries"]):
        content = {k: v for k, v in entry.items() if k != "entry_hash"}
        if content["prev_hash"] != prev_hash:
            return {"valid": False, "broken_at_index": i, "detail": f"entry {i}'s prev_hash doesn't match the actual previous entry's hash — chain was reordered or an entry was deleted"}
        recomputed = _hash_entry(content, prev_hash)
        if recomputed != entry["entry_hash"]:
            return {"valid": False, "broken_at_index": i, "detail": f"entry {i}'s stored hash doesn't match its content — this entry was edited after being written"}
        prev_hash = entry["entry_hash"]
    return {"valid": True, "broken_at_index": None, "detail": f"all {len(log['entries'])} entries verified intact"}


def review_analysis(analysis: dict, auto_approve: bool = False, reviewer: str = None, run_id: str = None) -> bool:
    log = load_log()
    reviewer = _reviewer_name(reviewer)
    if auto_approve:
        decision, note = "approved", "auto-approved (--auto flag; see README for what a real reviewer would check)"
    else:
        print("\n=== ANALYSIS REVIEW ===")
        print(json.dumps(analysis["case_volume"], indent=2))
        ans = input("Approve these top-line numbers as computed? [y/N/notes]: ").strip()
        decision = "approved" if ans.lower().startswith("y") else "flagged"
        note = ans if not ans.lower().startswith("y") else ""
    log = _append(log, "analysis", "analysis", decision, note, reviewer, run_id=run_id)
    save_log(log)
    return decision == "approved"


def review_section(section_name: str, text: str, auto_approve: bool = False, reviewer: str = None, run_id: str = None) -> bool:
    log = load_log()
    reviewer = _reviewer_name(reviewer)
    if auto_approve:
        decision, note = "approved", "auto-approved (--auto flag; see README for what a real reviewer would check)"
    else:
        print(f"\n=== SECTION REVIEW: {section_name} ===")
        print(text)
        ans = input("Approve this section for the final report? [y/N/notes]: ").strip()
        decision = "approved" if ans.lower().startswith("y") else "flagged"
        note = ans if not ans.lower().startswith("y") else ""
    log = _append(log, "section", section_name, decision, note, reviewer, run_id=run_id)
    save_log(log)
    return decision == "approved"


def latest_decision(log: dict, level: str, target: str, run_id: str = None):
    """report_builder.py needs 'what's the current decision for this
    section' — since the log is now an append-only list (an entry can be
    superseded by a later re-review), this returns the LAST matching entry,
    not the first. If run_id is given, only considers entries from that run
    — otherwise falls back to matching by level+target across all runs
    (legacy behavior, kept for the pre-run_id log format)."""
    matches = [e for e in log["entries"] if e["level"] == level and e["target"] == target]
    if run_id:
        scoped = [e for e in matches if e.get("run_id") == run_id]
        if scoped:
            return scoped[-1]
    return matches[-1] if matches else None


def entries_for_run(log: dict, run_id: str) -> list:
    """All entries belonging to a specific generation run — this is what
    db.py should persist, not the whole file, so run history stays accurate
    even as review_log.json accumulates entries across many runs over
    time."""
    return [e for e in log["entries"] if e.get("run_id") == run_id]


if __name__ == "__main__":
    log = load_log()
    result = verify_chain(log)
    print(json.dumps(result, indent=2))
    print(f"\n{len(log['entries'])} total entries in the audit log.")
