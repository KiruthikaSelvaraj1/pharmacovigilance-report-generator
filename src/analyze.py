"""
analyze.py — All deterministic, exact-answer computations.

Design principle (per the challenge brief): if Python can compute it exactly,
Python computes it. The LLM never sees raw rows and never does arithmetic —
it only receives the JSON this module produces, scoped per report section,
and writes prose *about* numbers it did not calculate.

Every function returns plain dict/list structures that are JSON-serializable,
so the same output can be (a) logged for the human-review gate, (b) hashed for
versioning, and (c) dropped straight into a prompt packet.
"""
import json
from pathlib import Path
import pandas as pd
import numpy as np
from parse import load_all

OUT_DIR = Path(__file__).resolve().parent.parent / "output"
OUT_DIR.mkdir(exist_ok=True)


def case_volume(case_df: pd.DataFrame) -> dict:
    total = len(case_df)
    serious = int((case_df["serious"] == "serious").sum())
    non_serious = total - serious
    return {
        "total_cases": total,
        "serious_cases": serious,
        "serious_pct": round(100 * serious / total, 1) if total else 0,
        "non_serious_cases": non_serious,
        "non_serious_pct": round(100 * non_serious / total, 1) if total else 0,
        "reporting_period_start": str(case_df["receivedate"].min().date()),
        "reporting_period_end": str(case_df["receivedate"].max().date()),
        "raw_row_count": int(case_df.attrs.get("raw_row_count", total)),
    }


def demographics(case_df: pd.DataFrame) -> dict:
    sex_counts = case_df["patient_patientsex"].fillna("unknown").value_counts().to_dict()
    age_counts = case_df["age_group"].value_counts().to_dict()
    country_counts = case_df["occurcountry"].fillna("unknown").value_counts().to_dict()
    age_known = case_df["patient_patientonsetage"].dropna()
    return {
        "sex": {str(k): int(v) for k, v in sex_counts.items()},
        "age_group": {str(k): int(v) for k, v in age_counts.items()},
        "age_stats_known_only": {
            "n_with_known_age": int(age_known.shape[0]),
            "n_missing_age": int(case_df["patient_patientonsetage"].isna().sum()),
            "median": float(age_known.median()) if not age_known.empty else None,
            "min": float(age_known.min()) if not age_known.empty else None,
            "max": float(age_known.max()) if not age_known.empty else None,
        },
        "country_occurcountry": {str(k): int(v) for k, v in sorted(country_counts.items(), key=lambda x: -x[1])},
    }


def reaction_analysis(reaction_df: pd.DataFrame, top_n: int = 15) -> dict:
    total_reactions = len(reaction_df)
    top_all = reaction_df["reaction"].value_counts().head(top_n)
    serious_reactions_df = reaction_df[reaction_df["serious"] == "serious"]
    top_serious = serious_reactions_df["reaction"].value_counts().head(top_n)

    by_sex = (
        reaction_df.groupby(["reaction", "patientsex"]).size().reset_index(name="n")
        .sort_values("n", ascending=False)
    )
    top_reactions_set = set(top_all.index)
    by_sex_top = by_sex[by_sex["reaction"].isin(top_reactions_set)]

    return {
        "total_reaction_mentions": total_reactions,
        "unique_reaction_terms": int(reaction_df["reaction"].nunique()),
        "top_reactions_overall": [{"reaction": k, "count": int(v)} for k, v in top_all.items()],
        "top_reactions_serious_cases": [{"reaction": k, "count": int(v)} for k, v in top_serious.items()],
        "note": "Counts are reaction mentions (MedDRA Preferred Term), not unique cases — a case may report more than one reaction. No System Organ Class field is present in the source data; reactions are reported at Preferred Term level only, per PADER_Starter_Guide.md Appendix B.",
    }


def outcomes(reaction_df: pd.DataFrame) -> dict:
    counts = reaction_df["outcome"].fillna("unknown").value_counts().to_dict()
    total = len(reaction_df)
    return {
        "by_reaction_mention": {str(k): int(v) for k, v in counts.items()},
        "total_reaction_mentions": total,
        "fatal_reaction_mentions": int(counts.get("fatal", 0)),
    }


def serious_case_breakdown(case_df: pd.DataFrame) -> dict:
    """Independent seriousness criteria flags — not mutually exclusive (Appendix A)."""
    flags = [
        "seriousnessdeath",
        "seriousnesslifethreatening",
        "seriousnesshospitalization",
        "seriousnessdisabling",
        "seriousnesscongenitalanomali",
        "seriousnessother",
    ]
    out = {}
    for f in flags:
        out[f] = int((case_df[f] == "yes").sum())
    out["total_cases"] = len(case_df)
    out["fulfillexpeditecriteria_yes"] = int((case_df["fulfillexpeditecriteria"] == "yes").sum())
    out["note"] = "Flags are independent yes/no criteria per case; a single case may meet more than one, so these do not sum to total serious cases."
    return out


def fifteen_day_alerts(case_df: pd.DataFrame, reaction_df: pd.DataFrame) -> dict:
    """Cases flagged fulfillexpeditecriteria == yes, treated as 15-day Alert
    population per PADER_Starter_Guide.md Appendix B (serious ~= expedited in
    this dataset)."""
    alert_cases = case_df[case_df["fulfillexpeditecriteria"] == "yes"].copy()
    fatal_ids = set(reaction_df[reaction_df["outcome"] == "fatal"]["safetyreportid"])
    alert_cases["is_fatal"] = alert_cases["safetyreportid"].isin(fatal_ids)
    return {
        "n_alert_cases": int(len(alert_cases)),
        "n_fatal": int(alert_cases["is_fatal"].sum()),
        "n_non_fatal": int((~alert_cases["is_fatal"]).sum()),
        "by_country": {str(k): int(v) for k, v in alert_cases["occurcountry"].fillna("unknown").value_counts().items()},
        "by_reporter_qualification": {
            str(k): int(v) for k, v in alert_cases["primarysource_qualification"].fillna("unknown").value_counts().items()
        },
    }


def trends_over_time(case_df: pd.DataFrame, reaction_df: pd.DataFrame) -> dict:
    """Monthly case volume + monthly counts for the top-3 overall reactions."""
    cd = case_df.dropna(subset=["receivedate"]).copy()
    cd["month"] = cd["receivedate"].dt.to_period("M").astype(str)
    monthly_cases = cd.groupby("month").size().sort_index()

    top3 = reaction_df["reaction"].value_counts().head(3).index.tolist()
    rd = reaction_df.dropna(subset=["receivedate"]).copy()
    rd["month"] = rd["receivedate"].dt.to_period("M").astype(str)
    monthly_reactions = {}
    for r in top3:
        s = rd[rd["reaction"] == r].groupby("month").size().sort_index()
        monthly_reactions[r] = {str(k): int(v) for k, v in s.items()}

    first_half = monthly_cases.iloc[: len(monthly_cases) // 2].sum()
    second_half = monthly_cases.iloc[len(monthly_cases) // 2:].sum()

    return {
        "monthly_case_counts": {str(k): int(v) for k, v in monthly_cases.items()},
        "top3_reactions_monthly": monthly_reactions,
        "first_half_period_cases": int(first_half),
        "second_half_period_cases": int(second_half),
    }


def reporter_and_duplicate_info(case_df: pd.DataFrame) -> dict:
    qual = case_df["primarysource_qualification"].fillna("unknown").value_counts().to_dict()
    report_type = case_df["reporttype"].fillna("unknown").value_counts().to_dict()
    n_flagged_duplicate = int(case_df["duplicate"].notna().sum())
    return {
        "reporter_qualification": {str(k): int(v) for k, v in qual.items()},
        "report_type": {str(k): int(v) for k, v in report_type.items()},
        "cases_flagged_as_duplicate": n_flagged_duplicate,
    }


def run_all() -> dict:
    raw, case_df, reaction_df = load_all()
    case_df.attrs["raw_row_count"] = len(raw)
    results = {
        "case_volume": case_volume(case_df),
        "demographics": demographics(case_df),
        "reaction_analysis": reaction_analysis(reaction_df),
        "outcomes": outcomes(reaction_df),
        "serious_case_breakdown": serious_case_breakdown(case_df),
        "fifteen_day_alerts": fifteen_day_alerts(case_df, reaction_df),
        "trends_over_time": trends_over_time(case_df, reaction_df),
        "reporter_and_duplicate_info": reporter_and_duplicate_info(case_df),
    }
    try:
        from signal_detection import run as run_signal_detection
        sex_results = run_signal_detection(subgroup_col="patientsex", min_reaction_count=3)
        age_results = run_signal_detection(subgroup_col="age_group", min_reaction_count=3)
        combined = sex_results + age_results
        notable = [r for r in combined if r["notable_by_conventional_screening_thresholds"]]
        notable.sort(key=lambda r: r["prr"], reverse=True)
        results["signal_detection"] = {"notable": notable[:15], "n_pairs_analyzed": len(combined)}
    except Exception as e:
        results["signal_detection"] = {"notable": [], "n_pairs_analyzed": 0, "error": str(e)}

    try:
        from expectedness import run as run_expectedness
        results["expectedness"] = run_expectedness()
    except Exception as e:
        results["expectedness"] = {"error": str(e)}

    return results


def case_index(case_df: pd.DataFrame, reaction_df: pd.DataFrame) -> list:
    """Full case listing so aggregate figures can be traced to individual cases
    (§8 of the starter guide). Not sent to the LLM — used directly to render
    the Case Index / Listing section and to back an evidence-tracing UI."""
    reactions_by_case = reaction_df.groupby("safetyreportid")["reaction"].apply(lambda s: "; ".join(s)).to_dict()
    outcomes_by_case = reaction_df.groupby("safetyreportid")["outcome"].apply(lambda s: "; ".join(s)).to_dict()
    rows = []
    for _, r in case_df.iterrows():
        cid = r["safetyreportid"]
        rows.append(
            {
                "case_id": str(cid),
                "reaction": reactions_by_case.get(cid, ""),
                "seriousness": r["serious"],
                "receivedate": str(r["receivedate"].date()) if pd.notna(r["receivedate"]) else "",
                "country": r["occurcountry"] if pd.notna(r["occurcountry"]) else "unknown",
                "outcome": outcomes_by_case.get(cid, ""),
            }
        )
    return rows


if __name__ == "__main__":
    results = run_all()
    (OUT_DIR / "analysis.json").write_text(json.dumps(results, indent=2, default=str))
    print(json.dumps(results["case_volume"], indent=2))
    print(f"\nFull results written to {OUT_DIR/'analysis.json'}")

    raw, case_df, reaction_df = load_all()
    idx = case_index(case_df, reaction_df)
    (OUT_DIR / "case_index.json").write_text(json.dumps(idx, indent=2, default=str))
    print(f"Case index ({len(idx)} cases) written to {OUT_DIR/'case_index.json'}")
