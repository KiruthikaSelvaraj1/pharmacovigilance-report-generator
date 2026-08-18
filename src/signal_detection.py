"""
signal_detection.py — Disproportionality analysis: PRR and ROR per reaction.

What this is, honestly: real pharmacovigilance signal detection compares a
product's reaction reporting rate against an EXTERNAL reference database
(e.g. all reports in FAERS for all drugs). We don't have that here. This
module implements the correct statistical method (2x2 contingency table,
PRR, ROR, chi-square) but uses an INTERNAL background — "this reaction
across the rest of this dataset" vs. "this reaction for cases with this
specific characteristic" — which is a legitimate exploratory technique
(e.g. "is this reaction disproportionately reported in patients aged 75+
compared to the rest of the cohort") but is NOT equivalent to a real
external-reference safety signal. This distinction is stated in every
output this module produces, not just here, because presenting an
internal-comparison PRR as if it were a real signal would be exactly the
kind of overclaiming the whole system is designed to prevent.

Method (standard 2x2 disproportionality table):
                    Reaction of interest    All other reactions
    Group of interest        a                      b
    Rest of cohort            c                      d

    PRR = (a / (a+b)) / (c / (c+d))
    ROR = (a * d) / (b * c)
    Chi-square (Yates-corrected) for a rough significance flag.

Conventional (non-authoritative, commonly cited) screening thresholds:
    PRR >= 2, chi-square >= 4, and a >= 3 cases — flagged as "notable",
    NOT as "signal", since a real signal determination needs the external
    reference population this module doesn't have.
"""
import math
from pathlib import Path
import json
import pandas as pd

from parse import load_all


def _prr_ror(a, b, c, d):
    """a,b,c,d are the 2x2 contingency table cells (see module docstring)."""
    if (a + b) == 0 or (c + d) == 0 or b == 0 or c == 0:
        return None, None, None
    prr = (a / (a + b)) / (c / (c + d))
    ror = (a * d) / (b * c) if (b * c) != 0 else None
    # Yates-corrected chi-square for the 2x2 table
    n = a + b + c + d
    numerator = n * (abs(a * d - b * c) - n / 2) ** 2
    denominator = (a + b) * (c + d) * (a + c) * (b + d)
    chi2 = numerator / denominator if denominator != 0 else None
    return round(prr, 3), (round(ror, 3) if ror else None), (round(chi2, 3) if chi2 else None)


def disproportionality_by_subgroup(reaction_df: pd.DataFrame, subgroup_col: str, min_reaction_count: int = 3) -> list:
    """
    For each (reaction, subgroup value) pair, compute PRR/ROR comparing that
    subgroup's reporting rate for that reaction against the rest of the
    cohort. subgroup_col must exist on reaction_df (e.g. 'patientsex' or an
    age-group column merged in beforehand).

    Returns a list of dicts, one per (reaction, subgroup) pair meeting
    min_reaction_count, sorted by PRR descending. Every record carries an
    explicit 'interpretation_caveat' field — this is not optional, callers
    (including the LLM context packets) must surface it.
    """
    total = len(reaction_df)
    results = []
    reactions = reaction_df["reaction"].value_counts()
    reactions = reactions[reactions >= min_reaction_count].index

    for subgroup_val in reaction_df[subgroup_col].dropna().unique():
        in_group = reaction_df[reaction_df[subgroup_col] == subgroup_val]
        out_group = reaction_df[reaction_df[subgroup_col] != subgroup_val]
        n_in, n_out = len(in_group), len(out_group)
        if n_in == 0 or n_out == 0:
            continue

        for reaction in reactions:
            a = int((in_group["reaction"] == reaction).sum())
            if a < min_reaction_count:
                continue
            b = n_in - a
            c = int((out_group["reaction"] == reaction).sum())
            d = n_out - c

            prr, ror, chi2 = _prr_ror(a, b, c, d)
            if prr is None:
                continue

            notable = bool(prr >= 2 and (chi2 or 0) >= 4 and a >= 3)
            low_sample = a < 5
            results.append(
                {
                    "reaction": reaction,
                    "subgroup_column": subgroup_col,
                    "subgroup_value": str(subgroup_val),
                    "a_cases_in_subgroup_with_reaction": a,
                    "b_cases_in_subgroup_other_reactions": b,
                    "c_cases_outside_subgroup_with_reaction": c,
                    "d_cases_outside_subgroup_other_reactions": d,
                    "prr": prr,
                    "ror": ror,
                    "chi_square_yates": chi2,
                    "notable_by_conventional_screening_thresholds": notable,
                    "low_sample_size_caveat": (
                        f"Based on only {a} case(s) in this subgroup with this reaction — PRR is "
                        "highly unstable at this sample size and should not be treated as reliable "
                        "without more cases." if low_sample else None
                    ),
                    "interpretation_caveat": (
                        "This compares reporting rates WITHIN this dataset only (subgroup vs. "
                        "rest of cohort), not against an external reference population. A real "
                        "pharmacovigilance signal determination requires comparison against "
                        "background reporting rates across a full safety database, which this "
                        "system does not have access to. 'Notable' here means it meets "
                        "conventional PRR/chi-square screening thresholds for this INTERNAL "
                        "comparison only — it is not a validated safety signal."
                    ),
                }
            )

    results.sort(key=lambda r: r["prr"], reverse=True)
    return results


def run(subgroup_col: str = "patientsex", min_reaction_count: int = 3) -> list:
    raw, case_df, reaction_df = load_all()
    if subgroup_col == "age_group" and "age_group" not in reaction_df.columns:
        age_map = case_df.set_index("safetyreportid")["age_group"].to_dict()
        reaction_df["age_group"] = reaction_df["safetyreportid"].map(age_map)
    return disproportionality_by_subgroup(reaction_df, subgroup_col, min_reaction_count)


if __name__ == "__main__":
    OUT_DIR = Path(__file__).resolve().parent.parent / "output"
    results = run(subgroup_col="patientsex", min_reaction_count=3)
    notable = [r for r in results if r["notable_by_conventional_screening_thresholds"]]
    print(f"{len(results)} (reaction, subgroup) pairs analyzed; {len(notable)} meet conventional screening thresholds.")
    for r in notable[:10]:
        print(f"  {r['reaction']} in {r['subgroup_column']}={r['subgroup_value']}: PRR={r['prr']}, chi2={r['chi_square_yates']}, n={r['a_cases_in_subgroup_with_reaction']}")
    OUT_DIR.mkdir(exist_ok=True)
    (OUT_DIR / "signal_detection.json").write_text(json.dumps(results, indent=2, default=str))
    print(f"\nFull results: {OUT_DIR/'signal_detection.json'}")
