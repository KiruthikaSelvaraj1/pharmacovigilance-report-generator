"""
src/test_audit_log.py — Proves the hash-chain tamper detection in
audit_log.py actually catches tampering, not just that it computes hashes.
Run: python src/test_audit_log.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from audit_log import _append, verify_chain, GENESIS_HASH


def fresh_log():
    return {"entries": []}


def test_empty_log_is_valid():
    log = fresh_log()
    result = verify_chain(log)
    assert result["valid"] is True
    print("PASS: empty log verifies as valid")


def test_untampered_chain_of_several_entries_is_valid():
    log = fresh_log()
    log = _append(log, "analysis", "analysis", "approved", "looks good", "alice")
    log = _append(log, "section", "reporting_period", "approved", "", "alice")
    log = _append(log, "section", "narrative_summary", "flagged", "too speculative", "bob")
    result = verify_chain(log)
    assert result["valid"] is True, result["detail"]
    print("PASS: untampered multi-entry chain verifies as valid")


def test_editing_a_decision_after_the_fact_is_detected():
    log = fresh_log()
    log = _append(log, "analysis", "analysis", "approved", "", "alice")
    log = _append(log, "section", "trends", "flagged", "needs more data", "alice")
    # simulate covering up a flag by changing it post-hoc
    log["entries"][1]["decision"] = "approved"
    result = verify_chain(log)
    assert result["valid"] is False
    assert result["broken_at_index"] == 1
    print("PASS: post-hoc decision edit is detected at the correct index")


def test_editing_a_note_after_the_fact_is_detected():
    log = fresh_log()
    log = _append(log, "section", "serious_cases_alerts", "flagged", "original honest note", "alice")
    log["entries"][0]["note"] = "sanitized note"
    result = verify_chain(log)
    assert result["valid"] is False
    print("PASS: post-hoc note edit is detected")


def test_deleting_a_middle_entry_is_detected():
    log = fresh_log()
    log = _append(log, "analysis", "analysis", "approved", "", "alice")
    log = _append(log, "section", "a", "approved", "", "alice")
    log = _append(log, "section", "b", "approved", "", "alice")
    del log["entries"][1]
    result = verify_chain(log)
    assert result["valid"] is False
    assert result["broken_at_index"] == 1
    print("PASS: deleting a middle entry is detected")


def test_reordering_entries_is_detected():
    log = fresh_log()
    log = _append(log, "section", "a", "approved", "", "alice")
    log = _append(log, "section", "b", "approved", "", "alice")
    log["entries"][0], log["entries"][1] = log["entries"][1], log["entries"][0]
    result = verify_chain(log)
    assert result["valid"] is False
    print("PASS: reordering entries is detected")


def test_first_entry_chains_from_genesis():
    log = fresh_log()
    log = _append(log, "analysis", "analysis", "approved", "", "alice")
    assert log["entries"][0]["prev_hash"] == GENESIS_HASH
    print("PASS: first entry correctly chains from the genesis hash")


if __name__ == "__main__":
    tests = [
        test_empty_log_is_valid,
        test_untampered_chain_of_several_entries_is_valid,
        test_editing_a_decision_after_the_fact_is_detected,
        test_editing_a_note_after_the_fact_is_detected,
        test_deleting_a_middle_entry_is_detected,
        test_reordering_entries_is_detected,
        test_first_entry_chains_from_genesis,
    ]
    failures = 0
    for t in tests:
        try:
            t()
        except AssertionError as e:
            print(f"FAIL: {t.__name__} — {e}")
            failures += 1
    print(f"\n{len(tests) - failures}/{len(tests)} passed.")
    sys.exit(1 if failures else 0)
