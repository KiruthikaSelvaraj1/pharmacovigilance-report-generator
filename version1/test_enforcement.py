"""
version1/test_enforcement.py — Proves the analysis-access enforcement in
analysis_access.py actually fires, rather than just existing in code no one
runs. Run: python version1/test_enforcement.py

No test framework dependency (kept zero-install on purpose) — plain
assertions, exits non-zero on failure so it's CI-friendly.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from analysis_access import RestrictedAnalysis, AnalysisAccessError


def test_allowed_key_readable():
    full = {"case_volume": {"total_cases": 1024}, "demographics": {"sex": {}}}
    r = RestrictedAnalysis(full, allowed_keys={"case_volume"}, section_key="test_section")
    assert r["case_volume"]["total_cases"] == 1024, "declared key should be readable"
    print("PASS: declared key is readable")


def test_undeclared_key_blocked():
    full = {"case_volume": {"total_cases": 1024}, "demographics": {"sex": {}}}
    r = RestrictedAnalysis(full, allowed_keys={"case_volume"}, section_key="test_section")
    try:
        _ = r["demographics"]
        assert False, "undeclared key access should have raised AnalysisAccessError"
    except AnalysisAccessError as e:
        assert "test_section" in str(e)
        assert "demographics" in str(e)
        print("PASS: undeclared key access raised AnalysisAccessError with actionable message")


def test_get_method_also_enforced():
    full = {"case_volume": {}, "signal_detection": {"notable": []}}
    r = RestrictedAnalysis(full, allowed_keys={"case_volume"}, section_key="test_section")
    try:
        _ = r.get("signal_detection", {})
        assert False, "r.get() on undeclared key should also raise, not silently return default"
    except AnalysisAccessError:
        print("PASS: .get() is enforced the same as [] access")


def test_key_not_in_full_analysis_at_all_uses_default():
    """A key that doesn't exist ANYWHERE (typo, or genuinely absent) should
    behave like normal dict.get — return the default — since that's not an
    access-control violation, just a missing analysis."""
    full = {"case_volume": {}}
    r = RestrictedAnalysis(full, allowed_keys={"case_volume"}, section_key="test_section")
    assert r.get("nonexistent_key", "default") == "default"
    print("PASS: truly nonexistent key falls through to default, not an enforcement error")


def test_end_to_end_misconfigured_report_type_fails_loudly():
    """The actual integration-level proof: generate.py's PADER_MISCONFIGURED_FOR_TESTING
    entry should produce an access_denied result, not silently succeed."""
    import json
    from generate_report import generate, REPORT_TYPES_PATH

    generate("PADER_MISCONFIGURED_FOR_TESTING", auto=True)
    from analyze import OUT_DIR
    report_text = (OUT_DIR / "report_output_PADER_MISCONFIGURED_FOR_TESTING.md").read_text()
    assert "SECTION GENERATION BLOCKED" in report_text, (
        "misconfigured report should show a blocked-section marker in the output, "
        "not silently render as if nothing were wrong"
    )
    print("PASS: end-to-end misconfigured report type fails loudly in the actual output")


if __name__ == "__main__":
    tests = [
        test_allowed_key_readable,
        test_undeclared_key_blocked,
        test_get_method_also_enforced,
        test_key_not_in_full_analysis_at_all_uses_default,
        test_end_to_end_misconfigured_report_type_fails_loudly,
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
