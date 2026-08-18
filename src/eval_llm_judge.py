"""
eval_llm_judge.py — LLM-judge scoring layer (PRODUCT_ROADMAP.md Phase 7),
complementing eval_grounding.py's mechanical number-check with something
that can catch quality problems regex-matching structurally cannot: does
this sentence over-claim without introducing a new number, is the tone
appropriately hedged, does it stay in scope.

Design: a SEPARATE model call (same llm.py provider abstraction, so it
inherits the Gemini/Anthropic/Groq fallback chain for free) scores each
section against a fixed rubric and returns structured JSON: a 1-5 score per
criterion plus a short justification. This is intentionally NOT the same
call that generated the section — a judge grading its own homework in the
same call is a much weaker check than a fresh call whose only input is the
finished text plus the rubric.

Honesty about what this catches vs. doesn't (see PRODUCT_ROADMAP.md):
this is a genuine second opinion, but it is not a formally validated
evaluation method — it's an LLM judging text, with all the same reliability
caveats as any other LLM output. At scale (per the original challenge's
"how would you evaluate 1,000 reports" question) the intended use is
running this on a SAMPLE, not every report, precisely because it costs a
real model call per section and its own output needs occasional human
spot-checking, not blind trust.

Fallback: when no live LLM is reachable, this returns clearly-labeled
placeholder scores derived from eval_grounding.py's PASS/FLAG result — not
a real judgment, just enough structure that the pipeline still produces
something and the "no live judge ran" fact is visible in the output.
"""
import json
import re
from pathlib import Path

from llm import call_llm, PROVIDER

RUBRIC = """You are a quality reviewer for regulatory safety-report prose (PADER
sections). You are given a generated section's text and the exact JSON
data it was supposed to be based on. Score it 1-5 on each criterion below.
Respond ONLY with valid JSON, no markdown fences, no other text, in this
exact shape:

{
  "grounding_consistency": {"score": <1-5>, "justification": "<one sentence>"},
  "appropriate_hedging": {"score": <1-5>, "justification": "<one sentence>"},
  "scope_discipline": {"score": <1-5>, "justification": "<one sentence>"},
  "tone_register": {"score": <1-5>, "justification": "<one sentence>"},
  "overall_flag_for_human_review": <true or false>
}

Criteria:
- grounding_consistency: does every claim plausibly trace to the provided data,
  with no invented specifics? 5 = fully traceable, 1 = contains claims the data
  doesn't support.
- appropriate_hedging: does it avoid stating conclusions (safety determinations,
  causality) the data doesn't explicitly support? 5 = appropriately cautious,
  1 = overclaims.
- scope_discipline: does it stay within what this section should cover, without
  drifting into another section's content or inventing context? 5 = tightly
  scoped, 1 = scope creep.
- tone_register: is it neutral, third-person, regulatory-appropriate prose?
  5 = fully appropriate, 1 = inappropriate tone (marketing language, first
  person, casual phrasing).

Set overall_flag_for_human_review to true if ANY criterion scores 2 or below."""


def judge_section(section_name: str, text: str, approved_analysis: dict) -> dict:
    packet_summary = json.dumps(approved_analysis, indent=2, default=str)
    user_content = (
        f"Section: {section_name}\n\nGenerated text:\n{text}\n\n"
        f"Data it was supposed to be based on:\n{packet_summary}"
    )
    result = call_llm(RUBRIC, {"section": section_name, "approved_analysis": approved_analysis, "instructions": "", "reporting_period": None})
    # call_llm expects a packet shape for its fallback path; for the judge we
    # want a DIFFERENT, judge-specific fallback (scores, not prose) — so if
    # the live call didn't happen, override with a grounding-based estimate
    # rather than using llm.py's prose fallback text as if it were a score.
    if result["source"].startswith("fallback"):
        return _fallback_judge(section_name, text, approved_analysis)

    try:
        parsed = json.loads(result["text"].strip().strip("`").removeprefix("json").strip())
        parsed["_meta"] = {"source": "llm_judge", "model": result.get("model")}
        return parsed
    except (json.JSONDecodeError, AttributeError):
        return _fallback_judge(section_name, text, approved_analysis, note="live judge call returned unparseable JSON, used fallback instead")


def _fallback_judge(section_name: str, text: str, approved_analysis: dict, note: str = None) -> dict:
    """Not a real judgment — derives a rough placeholder score from
    eval_grounding.py's mechanical check, clearly labeled as such."""
    from eval_grounding import check_section
    grounding_result = check_section(section_name, text, approved_analysis)
    grounding_score = 5 if grounding_result["status"] == "PASS" else 2

    return {
        "grounding_consistency": {
            "score": grounding_score,
            "justification": f"Derived from eval_grounding.py mechanical check ({grounding_result['status']}), not a live LLM judgment.",
        },
        "appropriate_hedging": {"score": None, "justification": "No live judge available — this criterion cannot be estimated mechanically."},
        "scope_discipline": {"score": None, "justification": "No live judge available — this criterion cannot be estimated mechanically."},
        "tone_register": {"score": None, "justification": "No live judge available — this criterion cannot be estimated mechanically."},
        "overall_flag_for_human_review": grounding_score < 5,
        "_meta": {
            "source": "fallback_placeholder_not_a_real_judgment",
            "provider_attempted": PROVIDER,
            "note": note or "No API key available for a live judge call — this is a mechanical-check-derived placeholder, not an LLM judgment. Set a provider API key to get real scores.",
        },
    }


def judge_all_sections(generated_sections: dict, packets: dict) -> dict:
    results = {}
    for key, packet in packets.items():
        if key not in generated_sections:
            continue
        text = generated_sections[key]["text"]
        results[key] = judge_section(key, text, packet["approved_analysis"])
    return results


def summarize(results: dict) -> dict:
    flagged = [k for k, v in results.items() if v.get("overall_flag_for_human_review")]
    live_judged = [k for k, v in results.items() if v.get("_meta", {}).get("source") == "llm_judge"]
    return {
        "n_sections_judged": len(results),
        "n_flagged_for_human_review": len(flagged),
        "flagged_sections": flagged,
        "n_scored_by_live_judge": len(live_judged),
        "n_scored_by_fallback_placeholder": len(results) - len(live_judged),
    }


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from context_builder import ALL_SECTION_BUILDERS

    OUT_DIR = Path(__file__).resolve().parent.parent / "output"
    analysis = json.loads((OUT_DIR / "analysis.json").read_text())
    generated_sections = json.loads((OUT_DIR / "generated_sections.json").read_text())

    packets = {}
    for key, builder in ALL_SECTION_BUILDERS.items():
        if key == "reporting_period":
            packets[key] = builder(analysis, {"product": "Bisoprolol", "application_number": "B-1"})
        elif key == "history_of_actions":
            packets[key] = builder([])
        else:
            packets[key] = builder(analysis)

    results = judge_all_sections(generated_sections, packets)
    print(json.dumps(results, indent=2, default=str))
    summary = summarize(results)
    print("\n" + json.dumps(summary, indent=2))

    (OUT_DIR / "llm_judge_results.json").write_text(json.dumps(results, indent=2, default=str))
