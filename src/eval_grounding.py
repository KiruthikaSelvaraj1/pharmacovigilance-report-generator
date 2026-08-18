"""
eval_grounding.py — A concrete (if partial) answer to "how would you evaluate
this at scale, not by eyeballing one report."

What it checks, automatically, for every generated section:
  1. Number extraction: pull every standalone integer/percentage token out of
     the generated text.
  2. Traceability: confirm each number appears somewhere in the flattened
     values of that section's approved_analysis packet (the JSON it was
     given). A number that appears in the text but NOT in the packet is a
     hallucination candidate and is flagged.
  3. Banned-phrase check: flag conclusion language ("no safety concerns",
     "confirmed signal", "causal relationship") that the system rules say
     should never appear unless present in the data itself — it never is,
     in this dataset, so any occurrence is a flag.

This does not require an LLM judge and runs in milliseconds per report, which
is the point: at 1,000 generated reports, a human cannot re-read every
sentence, but this check can run on all 1,000 and surface the handful that
need a human look. It is a necessary check, not a sufficient one — it cannot
tell you a sentence is *well-written* or *appropriately scoped*, only that
its numbers aren't invented. See README "How would you evaluate this at
scale" for what a fuller eval would add (LLM-judge rubric scoring, section
completeness checks, human spot-audit sampling).
"""
import re
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
OUT_DIR = BASE / "output"

BANNED_PHRASES = [
    "no safety concerns were identified",
    "confirmed emerging safety signal",
    "confirmed safety signal",
    "causal relationship between bisoprolol and",  # only ok if immediately followed by "cannot be established" etc — flagged for human check either way
    "definitively caused",
    "proven to cause",
]

# Matches integers/decimals/percentages, but not the leading '-' of a hyphenated
# range like "65-74" or a date like "2025-06" — those hyphens are separators,
# not minus signs, so each side is captured as its own positive number.
NUMBER_RE = re.compile(r"\d[\d,]*\.?\d*%?")

DATE_RE = re.compile(r"\b\d{4}-\d{2}(?:-\d{2})?\b")


def flatten_numbers(obj, acc=None):
    if acc is None:
        acc = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            # dict keys carry numbers too (e.g. age_group "65-74", monthly "2025-06")
            for m in NUMBER_RE.findall(str(k)):
                acc.add(m.rstrip("%").replace(",", ""))
            flatten_numbers(v, acc)
    elif isinstance(obj, list):
        for v in obj:
            flatten_numbers(v, acc)
    elif isinstance(obj, (int, float)):
        acc.add(str(obj))
        # also add common formatted variants
        if isinstance(obj, float) and obj == int(obj):
            acc.add(str(int(obj)))
    elif isinstance(obj, str):
        for m in NUMBER_RE.findall(obj):
            acc.add(m.rstrip("%").replace(",", ""))
    return acc


# Structural numbers that appear in fixed regulatory phrasing / section labels
# rather than as data claims (e.g. "15-day Alert", "21 CFR 314.80"). Not a
# data-grounding concern, so excluded from the flag list.
STRUCTURAL_ALLOWLIST = {"15", "21", "314", "80", "1", "2", "3"}


def check_section(section_name: str, text: str, approved_analysis: dict) -> dict:
    allowed_numbers = flatten_numbers(approved_analysis)
    text_wo_dates = DATE_RE.sub(" ", text)  # dates already validated structurally; don't double-count fragments
    found_numbers = {m.rstrip("%.").replace(",", "") for m in NUMBER_RE.findall(text_wo_dates)}
    unexplained = {n for n in found_numbers if n and n not in allowed_numbers and n not in STRUCTURAL_ALLOWLIST}

    banned_hits = [p for p in BANNED_PHRASES if p in text.lower()]

    return {
        "section": section_name,
        "n_numbers_in_text": len(found_numbers),
        "n_unexplained_numbers": len(unexplained),
        "unexplained_numbers": sorted(unexplained),
        "banned_phrase_hits": banned_hits,
        "status": "FLAG" if (unexplained or banned_hits) else "PASS",
    }


def run(generated_path=None, packets: dict = None):
    generated = json.loads((generated_path or OUT_DIR / "generated_sections.json").read_text())
    results = []
    for key, packet in (packets or {}).items():
        if key not in generated:
            continue
        r = check_section(key, generated[key]["text"], packet["approved_analysis"])
        results.append(r)
    return results


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from context_builder import ALL_SECTION_BUILDERS

    analysis = json.loads((OUT_DIR / "analysis.json").read_text())
    packets = {}
    for key, builder in ALL_SECTION_BUILDERS.items():
        if key == "reporting_period":
            packets[key] = builder(analysis, {"product": "Bisoprolol", "application_number": "B-1"})
        elif key == "history_of_actions":
            packets[key] = builder([])
        else:
            packets[key] = builder(analysis)

    results = run(packets=packets)
    print(json.dumps(results, indent=2))
    n_flag = sum(1 for r in results if r["status"] == "FLAG")
    print(f"\n{len(results) - n_flag}/{len(results)} sections passed automated grounding checks.")
