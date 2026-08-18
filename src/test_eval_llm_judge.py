"""
src/test_eval_llm_judge.py — Proves eval_llm_judge.py's JSON-parsing path
works on a realistic live response (mocked, since no API key is available
in this environment), not just that the fallback path runs.
Run: python src/test_eval_llm_judge.py
"""
import sys
import json
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import eval_llm_judge


def test_fallback_path_when_no_live_call():
    result = eval_llm_judge._fallback_judge(
        "test_section", "Some generated text.", {"case_volume": {"total_cases": 100}}
    )
    assert result["_meta"]["source"] == "fallback_placeholder_not_a_real_judgment"
    assert result["appropriate_hedging"]["score"] is None, "fallback must not fabricate a score it can't actually derive"
    print("PASS: fallback path correctly labels itself as a placeholder, doesn't fabricate unavailable scores")


def test_live_response_parses_correctly():
    """Mocks call_llm to return a realistic live model response and confirms
    judge_section correctly parses the JSON into the expected structure."""
    fake_response = {
        "text": json.dumps({
            "grounding_consistency": {"score": 5, "justification": "All numbers trace to the data."},
            "appropriate_hedging": {"score": 4, "justification": "Mostly cautious, one borderline phrase."},
            "scope_discipline": {"score": 5, "justification": "Stays within section scope."},
            "tone_register": {"score": 5, "justification": "Neutral regulatory tone throughout."},
            "overall_flag_for_human_review": False,
        }),
        "source": "llm_gemini",
        "model": "gemini-2.5-flash",
    }
    with patch("eval_llm_judge.call_llm", return_value=fake_response):
        result = eval_llm_judge.judge_section("narrative_summary", "Some well-grounded text.", {"case_volume": {}})

    assert result["grounding_consistency"]["score"] == 5
    assert result["overall_flag_for_human_review"] is False
    assert result["_meta"]["source"] == "llm_judge"
    assert result["_meta"]["model"] == "gemini-2.5-flash"
    print("PASS: live-response JSON correctly parsed into expected structure")


def test_live_response_with_markdown_fences_still_parses():
    """Real models sometimes wrap JSON in ```json fences despite instructions
    not to — confirms the stripping logic handles this."""
    fake_response = {
        "text": "```json\n" + json.dumps({
            "grounding_consistency": {"score": 2, "justification": "Contains an unsupported claim."},
            "appropriate_hedging": {"score": 2, "justification": "Overclaims causality."},
            "scope_discipline": {"score": 3, "justification": "Mostly in scope."},
            "tone_register": {"score": 4, "justification": "Reasonably neutral."},
            "overall_flag_for_human_review": True,
        }) + "\n```",
        "source": "llm_anthropic",
        "model": "claude-sonnet-4-5-20250929",
    }
    with patch("eval_llm_judge.call_llm", return_value=fake_response):
        result = eval_llm_judge.judge_section("trends", "Some overclaiming text.", {"trends_over_time": {}})

    assert result["overall_flag_for_human_review"] is True
    assert result["grounding_consistency"]["score"] == 2
    print("PASS: markdown-fenced JSON response still parses correctly")


def test_malformed_live_response_falls_back_gracefully():
    """If a live call returns garbage instead of valid JSON, judge_section
    must fall back rather than crash or silently return nonsense."""
    fake_response = {"text": "I cannot evaluate this section.", "source": "llm_gemini", "model": "gemini-2.5-flash"}
    with patch("eval_llm_judge.call_llm", return_value=fake_response):
        result = eval_llm_judge.judge_section("reaction_analysis", "Some text.", {"reaction_analysis": {}})

    assert result["_meta"]["source"] == "fallback_placeholder_not_a_real_judgment"
    assert "unparseable" in result["_meta"]["note"]
    print("PASS: malformed live response falls back gracefully instead of crashing")


def test_summarize_counts_correctly():
    results = {
        "a": {"overall_flag_for_human_review": True, "_meta": {"source": "llm_judge"}},
        "b": {"overall_flag_for_human_review": False, "_meta": {"source": "llm_judge"}},
        "c": {"overall_flag_for_human_review": False, "_meta": {"source": "fallback_placeholder_not_a_real_judgment"}},
    }
    summary = eval_llm_judge.summarize(results)
    assert summary["n_sections_judged"] == 3
    assert summary["n_flagged_for_human_review"] == 1
    assert summary["flagged_sections"] == ["a"]
    assert summary["n_scored_by_live_judge"] == 2
    assert summary["n_scored_by_fallback_placeholder"] == 1
    print("PASS: summarize() correctly separates live-judged from fallback-placeholder results")


if __name__ == "__main__":
    tests = [
        test_fallback_path_when_no_live_call,
        test_live_response_parses_correctly,
        test_live_response_with_markdown_fences_still_parses,
        test_malformed_live_response_falls_back_gracefully,
        test_summarize_counts_correctly,
    ]
    failures = 0
    for t in tests:
        try:
            t()
        except AssertionError as e:
            print(f"FAIL: {t.__name__} — {e}")
            failures += 1
        except Exception as e:
            print(f"ERROR: {t.__name__} — {type(e).__name__}: {e}")
            failures += 1
    print(f"\n{len(tests) - failures}/{len(tests)} passed.")
    sys.exit(1 if failures else 0)
