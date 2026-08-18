"""
expectedness.py — Determines whether each reported reaction is "listed"
(already in the product's approved label) or "unlisted" against a
structured label/CCDS input.

Honesty check (see PRODUCT_ROADMAP.md): the ENGINE here is real and
correctly implements the comparison logic §Appendix A of the starter guide
describes. What's illustrative, not real, is the label content itself —
we don't have Bisoprolol's actual current CCDS, so this ships with a
structured EXAMPLE label built from commonly known, publicly described
bisoprolol adverse effects (fatigue, dizziness, bradycardia, hypotension,
bronchospasm — matching what the reference sample PADER-style document
itself lists in its own "Adverse Reactions" section). A real deployment
replaces LABEL_EXAMPLE with the actual current CCDS, structured the same
way.

Matching is intentionally conservative: exact (case-insensitive) match
against the label's listed_reactions, plus a small synonym map for the
few terms MedDRA and typical label language commonly diverge on. It does
NOT do fuzzy/semantic matching — a wrong "close enough" match here is worse
than a missed one, since it would misclassify an unlisted reaction as
listed. Missed synonyms should be added to SYNONYM_MAP explicitly, not
guessed by string similarity.
"""
import json
from pathlib import Path
import pandas as pd

from parse import load_all

# Illustrative only — see module docstring. Structured to mirror what a real
# CCDS "Adverse Reactions" section would supply.
LABEL_EXAMPLE = {
    "product": "Bisoprolol",
    "label_version": "ILLUSTRATIVE EXAMPLE — not the real, current CCDS",
    "listed_reactions": [
        "Fatigue", "Dizziness", "Bradycardia", "Hypotension", "Bronchospasm",
        "Headache", "Nausea", "Diarrhoea", "Cold extremities", "Sleep disorder",
        "Depression", "Erectile dysfunction", "Muscle cramp", "Dyspnoea",
        "Palpitations", "Peripheral oedema", "Rash", "Pruritus",
    ],
}

SYNONYM_MAP = {
    "diarrhea": "diarrhoea",
    "dyspnea": "dyspnoea",
    "edema": "oedema",
    "peripheral edema": "peripheral oedema",
}


def _normalize(term: str) -> str:
    t = term.strip().lower()
    return SYNONYM_MAP.get(t, t)


def classify_expectedness(reaction_df: pd.DataFrame, label: dict = None) -> dict:
    label = label or LABEL_EXAMPLE
    listed_set = {_normalize(r) for r in label["listed_reactions"]}

    reaction_counts = reaction_df["reaction"].value_counts()
    listed_results, unlisted_results = [], []
    for reaction, count in reaction_counts.items():
        is_listed = _normalize(reaction) in listed_set
        entry = {"reaction": reaction, "count": int(count)}
        (listed_results if is_listed else unlisted_results).append(entry)

    serious_df = reaction_df[reaction_df["serious"] == "serious"]
    serious_unlisted = serious_df[
        ~serious_df["reaction"].apply(lambda r: _normalize(r) in listed_set)
    ]["reaction"].value_counts()

    return {
        "label_used": {"product": label["product"], "label_version": label["label_version"]},
        "listed_reactions_observed": listed_results,
        "unlisted_reactions_observed": unlisted_results,
        "n_unlisted_reaction_terms": len(unlisted_results),
        "n_listed_reaction_terms": len(listed_results),
        "serious_unlisted_reactions": [
            {"reaction": r, "count": int(c)} for r, c in serious_unlisted.items()
        ],
        "caveat": (
            f"Expectedness classification uses an ILLUSTRATIVE example label "
            f"({label['label_version']}), not the product's actual current approved "
            "labeling. Any 'unlisted' classification here is provisional and must be "
            "verified against the real CCDS/label before being treated as authoritative "
            "— this is exactly the gap the original exercise correctly scoped out for "
            "lack of real label data."
        ),
    }


def run(label: dict = None) -> dict:
    raw, case_df, reaction_df = load_all()
    return classify_expectedness(reaction_df, label)


if __name__ == "__main__":
    result = run()
    print(f"Listed reaction terms observed: {result['n_listed_reaction_terms']}")
    print(f"Unlisted reaction terms observed: {result['n_unlisted_reaction_terms']}")
    print(f"\nTop unlisted (by count):")
    for r in sorted(result["unlisted_reactions_observed"], key=lambda x: -x["count"])[:10]:
        print(f"  {r['reaction']}: {r['count']}")
    print(f"\nSerious + unlisted:")
    for r in result["serious_unlisted_reactions"][:10]:
        print(f"  {r['reaction']}: {r['count']}")

    OUT_DIR = Path(__file__).resolve().parent.parent / "output"
    OUT_DIR.mkdir(exist_ok=True)
    (OUT_DIR / "expectedness.json").write_text(json.dumps(result, indent=2, default=str))
