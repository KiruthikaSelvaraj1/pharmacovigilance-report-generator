"""
db.py — SQLite storage for report run history (PRODUCT_ROADMAP.md Phase 5).

Why this exists: JSON files in output/ get overwritten on every run — there
is no way to ask "show me the last 5 PADERs for this product" or "compare
this report's serious-case count to the previous reporting period's"
without it. This module adds a durable, queryable store alongside the
existing JSON outputs (which stay — they're still the easiest way to
inspect a single run, and nothing here removes them).

Schema (four tables, deliberately simple — this is not trying to be a real
safety database, just enough structure for history/comparison queries):

  report_runs        — one row per generation run: id, report_type, product,
                        reporting period, generated_at, model_used
  analyses            — one row per (run_id, analysis_key): the JSON blob
                        for that piece of analysis.json, queryable by key
  generated_sections  — one row per (run_id, section_key): the generated
                        text + source (llm/fallback) + model
  review_entries      — one row per audit_log.py entry, FK'd to run_id, so
                        review history is queryable per run too

No ORM — plain sqlite3 + parameterized queries. Zero extra dependencies
(sqlite3 is stdlib).
"""
import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

DB_PATH = Path(__file__).resolve().parent.parent / "output" / "genar.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS report_runs (
    run_id TEXT PRIMARY KEY,
    report_type TEXT NOT NULL,
    product TEXT NOT NULL,
    reporting_period_start TEXT,
    reporting_period_end TEXT,
    generated_at TEXT NOT NULL,
    model_used TEXT
);

CREATE TABLE IF NOT EXISTS analyses (
    run_id TEXT NOT NULL REFERENCES report_runs(run_id),
    analysis_key TEXT NOT NULL,
    json_value TEXT NOT NULL,
    PRIMARY KEY (run_id, analysis_key)
);

CREATE TABLE IF NOT EXISTS generated_sections (
    run_id TEXT NOT NULL REFERENCES report_runs(run_id),
    section_key TEXT NOT NULL,
    text TEXT NOT NULL,
    source TEXT NOT NULL,
    model TEXT,
    PRIMARY KEY (run_id, section_key)
);

CREATE TABLE IF NOT EXISTS review_entries (
    run_id TEXT NOT NULL REFERENCES report_runs(run_id),
    seq INTEGER NOT NULL,
    level TEXT NOT NULL,
    target TEXT NOT NULL,
    decision TEXT NOT NULL,
    note TEXT,
    reviewer TEXT NOT NULL,
    reviewed_at TEXT NOT NULL,
    entry_hash TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    PRIMARY KEY (run_id, seq)
);
"""


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def _new_run_id(report_type: str) -> str:
    return f"{report_type}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"


def save_run(report_type: str, product: str, analysis: dict, generated_sections: dict,
             review_log: dict, model_used: str, conn: sqlite3.Connection = None) -> str:
    """Persists one full report generation run. Returns the run_id."""
    own_conn = conn is None
    conn = conn or get_connection()
    run_id = _new_run_id(report_type)
    cv = analysis.get("case_volume", {})

    conn.execute(
        "INSERT INTO report_runs (run_id, report_type, product, reporting_period_start, "
        "reporting_period_end, generated_at, model_used) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (run_id, report_type, product, cv.get("reporting_period_start"),
         cv.get("reporting_period_end"), datetime.now(timezone.utc).isoformat(), model_used),
    )

    for key, value in analysis.items():
        conn.execute(
            "INSERT INTO analyses (run_id, analysis_key, json_value) VALUES (?, ?, ?)",
            (run_id, key, json.dumps(value, default=str)),
        )

    for key, result in generated_sections.items():
        conn.execute(
            "INSERT INTO generated_sections (run_id, section_key, text, source, model) "
            "VALUES (?, ?, ?, ?, ?)",
            (run_id, key, result.get("text", ""), result.get("source", ""), result.get("model")),
        )

    for seq, entry in enumerate(review_log.get("entries", [])):
        conn.execute(
            "INSERT INTO review_entries (run_id, seq, level, target, decision, note, reviewer, "
            "reviewed_at, entry_hash, prev_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (run_id, seq, entry["level"], entry["target"], entry["decision"], entry.get("note", ""),
             entry["reviewer"], entry["reviewed_at"], entry["entry_hash"], entry["prev_hash"]),
        )

    conn.commit()
    if own_conn:
        conn.close()
    return run_id


def get_run_history(product: str = None, report_type: str = None, conn: sqlite3.Connection = None) -> list:
    """Returns run summaries, most recent first, optionally filtered."""
    own_conn = conn is None
    conn = conn or get_connection()
    conn.row_factory = sqlite3.Row
    query = "SELECT * FROM report_runs WHERE 1=1"
    params = []
    if product:
        query += " AND product = ?"
        params.append(product)
    if report_type:
        query += " AND report_type = ?"
        params.append(report_type)
    query += " ORDER BY generated_at DESC"
    rows = [dict(r) for r in conn.execute(query, params).fetchall()]
    if own_conn:
        conn.close()
    return rows


def get_analysis_value(run_id: str, analysis_key: str, conn: sqlite3.Connection = None):
    own_conn = conn is None
    conn = conn or get_connection()
    row = conn.execute(
        "SELECT json_value FROM analyses WHERE run_id = ? AND analysis_key = ?", (run_id, analysis_key)
    ).fetchone()
    if own_conn:
        conn.close()
    return json.loads(row[0]) if row else None


def compare_runs(run_id_a: str, run_id_b: str, analysis_key: str = "case_volume", conn: sqlite3.Connection = None) -> dict:
    """Compares one analysis field between two runs — the concrete building
    block for 'compare this PADER to the previous one' from the roadmap."""
    own_conn = conn is None
    conn = conn or get_connection()
    a = get_analysis_value(run_id_a, analysis_key, conn)
    b = get_analysis_value(run_id_b, analysis_key, conn)
    if own_conn:
        conn.close()

    diff = {}
    if isinstance(a, dict) and isinstance(b, dict):
        for key in set(a.keys()) | set(b.keys()):
            va, vb = a.get(key), b.get(key)
            if va != vb:
                diff[key] = {"run_a": va, "run_b": vb}
    return {"run_a": run_id_a, "run_b": run_id_b, "analysis_key": analysis_key, "differences": diff}


def get_review_history(run_id: str, conn: sqlite3.Connection = None) -> list:
    own_conn = conn is None
    conn = conn or get_connection()
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM review_entries WHERE run_id = ? ORDER BY seq", (run_id,)
    ).fetchall()]
    if own_conn:
        conn.close()
    return rows


if __name__ == "__main__":
    # Import from the existing JSON outputs of the most recent run, so this
    # is testable against real data without re-running the whole pipeline.
    OUT_DIR = Path(__file__).resolve().parent.parent / "output"
    analysis = json.loads((OUT_DIR / "analysis.json").read_text())
    generated_sections = json.loads((OUT_DIR / "generated_sections.json").read_text())
    review_log = json.loads((OUT_DIR / "review_log.json").read_text())
    run_meta = json.loads((OUT_DIR / "run_meta.json").read_text()) if (OUT_DIR / "run_meta.json").exists() else {}

    run_id = save_run(
        report_type="PADER",
        product="Bisoprolol",
        analysis=analysis,
        generated_sections=generated_sections,
        review_log=review_log,
        model_used=run_meta.get("model_used", "unknown"),
    )
    print(f"Saved run: {run_id}")

    history = get_run_history(product="Bisoprolol")
    print(f"\nRun history for Bisoprolol ({len(history)} runs):")
    for r in history:
        print(f"  {r['run_id']} | {r['report_type']} | {r['reporting_period_start']} to {r['reporting_period_end']} | model: {r['model_used']}")

    review = get_review_history(run_id)
    print(f"\n{len(review)} review entries for this run.")
