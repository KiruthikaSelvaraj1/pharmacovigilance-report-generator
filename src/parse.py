"""
parse.py — Load and normalize the raw ICSR line-listing.

Structural facts about this dataset (verified by inspection, see README):
  - 1,068 rows, 1,024 unique safetyreportid values.
  - Most cases (983) are a single row. 38 cases have 2 rows, 3 cases have 3 rows
    (these look like separate case-version / drug-record rows for the same case).
  - Within a single row, `patient_reaction_reactionmeddrapt` and
    `patient_reaction_reactionoutcome` are comma-joined lists — one row can carry
    many reactions for the same case, each with its own outcome, positionally
    aligned. A few rows (6) have a mismatched reaction/outcome count; those are
    handled defensively (outcome padded with 'unknown' / truncated).

Two views are produced:
  - case_df   : one row per unique safetyreportid (deduplicated), used for all
                case-level counts (total cases, serious/non-serious, demographics).
  - reaction_df: one row per (safetyreportid, reaction) pair, used for all
                reaction-level counts (top reactions, reaction x age, etc).
"""
import pandas as pd
import numpy as np
from pathlib import Path

RAW_PATH = Path(__file__).resolve().parent.parent / "data_raw.xlsx"


def _split(cell):
    if pd.isna(cell):
        return []
    return [x.strip() for x in str(cell).split(",")]


def load_raw(path: Path = RAW_PATH) -> pd.DataFrame:
    df = pd.read_excel(path)
    df["receivedate"] = pd.to_datetime(df["receivedate"].astype(str), format="%Y%m%d", errors="coerce")
    return df


def build_case_df(df: pd.DataFrame) -> pd.DataFrame:
    """One row per unique safetyreportid. Where a case spans multiple raw rows,
    take the first row for scalar fields (country, sex, age, seriousness flags —
    these are consistent per case in this dataset) and the earliest receivedate."""
    df_sorted = df.sort_values("receivedate")
    case_df = df_sorted.groupby("safetyreportid", as_index=False).first()
    # earliest receive date per case, in case of multi-row cases
    earliest = df.groupby("safetyreportid")["receivedate"].min().rename("receivedate_earliest")
    case_df = case_df.merge(earliest, on="safetyreportid", how="left")
    case_df["receivedate"] = case_df["receivedate_earliest"]
    case_df = case_df.drop(columns=["receivedate_earliest"])
    return case_df


def build_reaction_df(df: pd.DataFrame) -> pd.DataFrame:
    """Explode comma-joined reaction/outcome cells into one row per reaction,
    keyed to safetyreportid so reaction-level counts aggregate correctly even
    for multi-reaction cases and multi-row cases."""
    records = []
    for _, row in df.iterrows():
        reactions = _split(row["patient_reaction_reactionmeddrapt"])
        outcomes = _split(row["patient_reaction_reactionoutcome"])
        # defensive alignment for the small number of mismatched rows
        if len(outcomes) < len(reactions):
            outcomes = outcomes + ["unknown"] * (len(reactions) - len(outcomes))
        elif len(outcomes) > len(reactions):
            outcomes = outcomes[: len(reactions)]
        for reaction, outcome in zip(reactions, outcomes):
            if not reaction or reaction.lower() == "nan":
                continue
            records.append(
                {
                    "safetyreportid": row["safetyreportid"],
                    "reaction": reaction,
                    "outcome": outcome,
                    "serious": row["serious"],
                    "occurcountry": row["occurcountry"],
                    "patientsex": row["patient_patientsex"],
                    "patientonsetage": row["patient_patientonsetage"],
                    "receivedate": row["receivedate"],
                    "seriousnessdeath": row["seriousnessdeath"],
                    "seriousnesslifethreatening": row["seriousnesslifethreatening"],
                }
            )
    return pd.DataFrame.from_records(records)


def age_group(age):
    if pd.isna(age):
        return "Unknown"
    age = float(age)
    if age < 18:
        return "0-17"
    if age < 45:
        return "18-44"
    if age < 65:
        return "45-64"
    if age < 75:
        return "65-74"
    return "75+"


def load_all():
    raw = load_raw()
    case_df = build_case_df(raw)
    case_df["age_group"] = case_df["patient_patientonsetage"].apply(age_group)
    reaction_df = build_reaction_df(raw)
    return raw, case_df, reaction_df


if __name__ == "__main__":
    raw, case_df, reaction_df = load_all()
    print(f"raw rows: {len(raw)}")
    print(f"unique cases: {len(case_df)}")
    print(f"exploded reaction rows: {len(reaction_df)}")
    print(f"reporting period: {case_df.receivedate.min().date()} to {case_df.receivedate.max().date()}")
