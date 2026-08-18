# From Challenge Prototype to Real Product — Roadmap

This document tracks the evolution of the GenAR PADER prototype into a system
a real pharmacovigilance team could plausibly use. Honest framing up front:
some of this is genuinely buildable solo; some of it requires things a solo
project cannot get (a licensed MedDRA dictionary, a validated safety
database, regulatory sign-off). This roadmap is explicit about which is
which, so effort goes where it compounds.

## What "real" actually requires vs. what we can build

| Capability | Blocked by | What we do instead |
|---|---|---|
| MedDRA SOC-level coding | MedDRA is a paid, licensed terminology (ICH/MSSO) | Build the *architecture* to plug in a real MedDRA lookup later; use a small illustrative SOC mapping, clearly labeled as non-authoritative |
| A real product label / CCDS as expectedness reference | We don't have Bisoprolol's actual current CCDS | Build a genuinely working expectedness *engine* against a structured label input; ship it with a realistic example label so the mechanism is provably correct, labeled clearly as illustrative |
| 21 CFR Part 11 audit-trail compliance | This needs legal/QA sign-off, not just code | Build technically-real tamper-evidence (hash chaining, append-only log) — genuinely useful, just not formally validated |
| A real safety database backend | No such system available to a solo project | Build against a local structured store (SQLite) that has the right shape to swap for Argus/Veeva Vault Safety later |

**What's fully buildable and genuinely valuable regardless of licensing:**
signal detection statistics (PRR/ROR), the expectedness *engine* (not the
data), config-enforced generalization, audit-trail-style logging, a real
review UI, and a proper evaluation pipeline. These are where the roadmap
focuses.

## Phases

### Phase 1 — Signal Detection (Disproportionality Analysis)
Add real pharmacovigilance statistics: PRR (Proportional Reporting Ratio) and
ROR (Reporting Odds Ratio) for each reaction, comparing observed reporting
rate against the rest of the dataset as a naive background. This is the
single highest-value, license-free addition — it's genuinely how real
signal detection works, just simplified (a real system compares against an
external reference database, not the same dataset).
**Status: DONE.** `src/signal_detection.py` — computes PRR/ROR/chi-square
per (reaction, subgroup) pair for sex and age-group subgroups, flags
"notable" pairs by conventional screening thresholds, and carries an
explicit interpretation caveat through every layer (analysis → context
packet → LLM instructions → fallback template → final report). On the real
dataset it surfaces clinically plausible patterns (e.g. erectile dysfunction
disproportionate in 45-64 age group — a known beta-blocker effect; pregnancy-
related events clustering in younger patients). Wired into the report as a
new, clearly-separated 9th section so it's never confused with the eight
sections the original challenge spec required.

### Phase 2 — Expectedness Engine
A structured label/CCDS ingestion format + comparison logic that correctly
flags a reaction as "listed" or "unlisted" against a supplied label. Ships
with an illustrative example label. Real deployment swaps in the actual
CCDS.
**Status: DONE.** `src/expectedness.py` — exact (case-insensitive, synonym-
mapped) matching against a structured example label, deliberately NOT
fuzzy/semantic matching (a wrong "close enough" match would be worse than a
miss). Every output carries a caveat that the label is illustrative, not the
real current CCDS — enforced at the prompt-instruction level, not just
documented. On the real dataset, correctly surfaces Acute kidney injury (81
cases) and Drug interaction (45 cases) as the top serious+unlisted reactions
— genuinely useful pharmacovigilance information, contingent on swapping in
the real label.

### Phase 3 — Config-Enforced Generalization
Make `analyses_required` in `version1/report_types.json` actually enforced
— a section that requests an analysis it didn't declare should fail loudly,
not silently succeed. Add a proper analysis registry so new analyses can be
added by config + one function, not scattered code changes.
**Status: DONE.** `src/analysis_access.py` — `RestrictedAnalysis` wraps the
full analysis dict per section, permitting only declared keys; any
undeclared access raises `AnalysisAccessError` naming the section and the
missing declaration. `report_types.json`'s `analyses_required` lists were
corrected against the actual code (verified by grep against every `a[...]`
access in `context_builder.py`) and now include the two new Phase 1/2
sections. A deliberately-broken `PADER_MISCONFIGURED_FOR_TESTING` entry plus
`version1/test_enforcement.py` (5/5 passing, including a full end-to-end
integration check) prove the enforcement actually fires rather than just
existing as an unused class. `src/main.py` (v0) is intentionally left
unrestricted — enforcement lives in the v1 config-driven path, since v0 has
no per-section config to enforce against.

### Phase 4 — Audit Trail Hardening
Hash-chain `review_log.json` entries (each entry includes a hash of the
previous entry) so tampering is detectable. Add a "who" field alongside
"when" for every review decision — this needs *some* identity concept even
if it's just a name string for now.
**Status: DONE.** `src/audit_log.py` replaces `human_review.py`. Every
review decision (analysis-level and section-level) is an append-only entry
whose hash covers its own content plus the previous entry's hash — editing
or deleting any past entry breaks every hash from that point forward.
`verify_chain()` recomputes the whole chain and reports exactly which entry
broke and why. Proven, not just implemented: `src/test_audit_log.py` (7/7
passing) includes real tamper attempts — editing a decision post-hoc,
editing a note, deleting a middle entry, reordering entries — and confirms
each is caught with the correct index. Reviewer identity is a plain string
(`GENAR_REVIEWER_NAME` env var or explicit argument) — genuinely useful for
"who approved this," honestly not a real auth system (see the "what real
Part 11 compliance needs" table above).

### Phase 5 — Structured Storage
Move from JSON files to SQLite (still zero-infra, still solo-buildable) so
multiple report runs, multiple products, and historical comparison
("compare this PADER to the previous one") become queryable instead of
file-hunting.
**Status: DONE.** `src/db.py` — SQLite (stdlib, zero new dependencies)
alongside the existing JSON outputs, not replacing them. Four tables:
`report_runs`, `analyses`, `generated_sections`, `review_entries`. Real bug
caught and fixed during testing: the audit log accumulates entries across
every run in a session (by design — it's append-only), so the first version
of `save_run` was attributing an entire session's review history to
whichever run saved last. Fixed by threading a `run_id` through
`audit_log.py`'s `review_analysis`/`review_section` calls and adding
`entries_for_run()` to scope correctly — verified against real multi-run
output (4 runs in one session: 10, 10, 8, and 2 review entries respectively,
each now correctly attributed). `compare_runs()` gives the concrete
building block for "what changed since the last PADER."

### Phase 6 — Real Review UI
A small local web UI (Streamlit or Flask+HTML) replacing the CLI review
prompts — approve/flag sections with the actual generated text visible,
plus the "click a sentence, see the data" evidence-tracing idea from the
original challenge's Version 1 suggestions.
**Status: DONE.** `ui/review_app.py` — run with `streamlit run
ui/review_app.py`. Lists runs from the SQLite history (Phase 5), shows
audit-log chain integrity status at the top (Phase 4's `verify_chain()`
surfaced directly in the UI), and for each section shows the generated text
alongside a picker for the exact `approved_analysis` JSON field it was
built from — the evidence-tracing piece. Approve/Flag buttons write through
the SAME `audit_log.py` hash-chain the CLI path uses, not a parallel one.
Verified with Streamlit's own `AppTest` framework (not just "the server
didn't crash" — actual script execution, zero exceptions, and a real
Approve/Flag button click each confirmed by checking the audit log actually
grew by one entry). Known gap, stated honestly: approving here doesn't yet
trigger report_output.md to regenerate — that's still a separate command,
noted in the UI itself.

### Phase 7 — Evaluation at Scale
Build the LLM-judge layer sketched in the original README: a second model
call scoring generated sections against a rubric (tone, hedging, no scope
creep), run on a sample, plus a golden-report regression set.
**Status: DONE (judge layer; golden-report regression set not built — see
Known Limitations).** `src/eval_llm_judge.py` — a genuinely SEPARATE model
call (not the same call that generated the section) scores each section on
4 criteria (grounding consistency, appropriate hedging, scope discipline,
tone) via the same provider abstraction as generation, so it inherits the
Gemini/Anthropic/Groq fallback chain. When no live model is reachable, it
returns an honestly-labeled placeholder derived from `eval_grounding.py`
rather than fabricating scores it can't actually produce — the three
criteria a mechanical check can't estimate (hedging, scope, tone) come back
as `null`, not a guessed number. Proven via `src/test_eval_llm_judge.py`
(5/5 passing) using mocked live responses, since no API key was available
in this environment — tests cover clean JSON parsing, markdown-fence
stripping (a real quirk models exhibit despite instructions), and graceful
fallback on malformed responses. On the actual generated report, correctly
flagged `narrative_summary` for review — the same section
`eval_grounding.py` independently flagged, a useful cross-check between the
two evaluation layers.

---
*Started: this session. Update this file's status lines as phases complete.*
