# AI-Powered Pharmacovigilance Report Generation System

**Personal Learning Project**

A Python-based system that demonstrates how to combine deterministic data analysis with LLM-powered narrative generation to create structured, evidence-backed pharmaceutical safety reports.

---

## Project Purpose

This project explores a critical challenge in pharmaceutical safety: **how to automatically generate regulatory reports that are both data-accurate AND naturally written, without sacrificing transparency or traceability.**

The core question: Can we build a system where:
- Every number in the report is computed deterministically from data (no LLM counting)
- Every sentence reads naturally and is written by an AI language model
- All outputs are fully traceable back to the source data
- The system works even without internet or API access (graceful degradation)

---

## Who is this for?

- **Pharmacovigilance teams** exploring AI automation for report writing
- **AI/ML students** learning about prompt engineering and LLM grounding
- **Developers** interested in building human-in-the-loop AI systems
- **Researchers** studying hallucination prevention in AI-generated content

---

## The Core Problem

Pharmaceutical companies must submit **Periodic Adverse Drug Experience Reports (PADER)** containing:
- Quantitative data (case counts, demographics, reaction frequencies)
- Qualitative narrative (explaining what the data means)

Today, this is done manually:
1. Analyst computes metrics from raw ICSR data
2. Different analyst writes the narrative in prose
3. Manual review finds errors, inconsistencies, and unsupported claims

This is slow, error-prone, and doesn't scale to 1,000+ reports.

---

## The Solution: Structured Separation

This system separates concerns:

**Layer 1: Deterministic Analysis (Python)**
- Load and validate raw ICSR data
- Compute all required metrics (counts, breakdowns, trends)
- Output: `analysis.json` (single source of truth)

**Layer 2: Human Review Gate**
- Reviewer approves/flags the computed metrics
- Prevents downstream report errors

**Layer 3: Section-wise Narrative Generation (LLM)**
- For each report section, build a scoped context packet
- Pass **only** the validated metrics to the LLM (never raw data)
- LLM generates fluent, regulatory-toned prose
- System prompt enforces hard grounding rules

**Layer 4: Human Review Gate**
- Reviewer approves each generated section
- Flagged sections show explicit "PENDING REVIEW" placeholders

**Output: Final Report**
- Markdown report with metadata showing which sections were LLM-generated vs. fallback
- Full traceability logs in `review_log.json`

---

## Key Features

✅ **No silent errors:** Every number must come from the data, never from the LLM  
✅ **Grounded by design:** LLM never sees raw data, only validated analysis packets  
✅ **Transparent:** Report header states which provider/model was used  
✅ **Works offline:** Includes deterministic fallback templates when no API is available  
✅ **Human-verified:** Two explicit approval gates (analysis + sections)  
✅ **Multi-model support:** Swappable LLM providers (Gemini, Anthropic, Groq)  
✅ **Extensible:** Config-driven report types (PADER, PSUR_LITE, custom)  

---

## The Real Core: Separation of Concerns

The key insight is this: **Don't ask the LLM to do math. Ask it to write.**

```
LLM ❌ Can't reliably count cases or compute percentages
LLM ✅ Can write fluent regulatory prose from structured data

Python ✅ Can count cases and compute percentages perfectly
Python ❌ Generates mechanical, template-based prose
```

By rigorously separating these, we get:
- Provably correct numbers (Python)
- Naturally readable prose (LLM)
- No hallucinations or fabricated figures
- Full auditability

---

## How to run it

**Setup:** Provide the dataset file `Bisoprolol_icsr_sample_1068rows.xlsx` (renamed to
`data_raw.xlsx`, or edit `src/parse.py::RAW_PATH`) in the project root.

```bash
cd src
pip install -r ../requirements.txt
python main.py --auto                    # automated run
# or, for interactive review:
python main.py
```

Outputs land in `output/`:
- `analysis.json` — every computed number (the single source of truth)
- `case_index.json` / `case_index.csv` — full 1,024-case listing
- `generated_sections.json` — raw per-section LLM (or fallback) output
- `review_log.json` — the human-review decision trail
- `report_output.md` — the final assembled report

**To use a live model instead of the offline fallback:**

Default provider is **Gemini** (free tier, no card needed for most regions):
1. Get a free key at https://aistudio.google.com/apikey
2. ```bash
   export GEMINI_API_KEY=AIza...
   python main.py --auto
   ```

Other providers are also supported (`anthropic`, `groq`) if you'd rather use
one of those — set `GENAR_PROVIDER` accordingly:
```bash
export GENAR_PROVIDER=anthropic       # or groq
export ANTHROPIC_API_KEY=sk-...       # or GROQ_API_KEY for groq (also free, https://console.groq.com/keys)
export GENAR_MODEL=claude-sonnet-4-5-20250929   # optional override, see llm.py DEFAULT_MODELS
python main.py --auto
```
Without any key, the pipeline still runs end-to-end and produces a real report —
see "Where AI is used vs. deterministic code" below for why that's safe to
demo.

**Version 1 (config-driven second report type):**
```bash
cd ..
python version1/generate_report.py PADER        # same as src/main.py, config-driven
python version1/generate_report.py PSUR_LITE    # a second report type, zero new code
```

**Grounding evaluator:**
```bash
cd src && python eval_grounding.py
```

---

## Architecture

See `architecture.md` for the diagram. In short:

```
raw data → parse.py → analyze.py (deterministic) → analysis.json
                                                          │
                                          Human Review Gate 1 (analysis)
                                                          │
                                        context_builder.py (per-section packets)
                                                          │
                                   llm.py (Anthropic API, or offline fallback)
                                                          │
                                          Human Review Gate 2 (per section)
                                                          │
                                        report_builder.py → report_output.md
```

Seven sections are generated as seven independent, scoped LLM calls — not one
call for the whole report. The Case Index / Listing section is rendered
directly from `analysis.json`, not generated by the LLM at all (it's a table,
not prose — nothing for a model to add).

---

## Where AI is used vs. deterministic code, and why

**Deterministic (Python/pandas), never the model:**
- Case deduplication (1,068 rows → 1,024 unique cases)
- Every count, percentage, and breakdown: total/serious/non-serious, age
  group, sex, country, top reactions, outcomes, 15-day alert figures,
  monthly trend counts
- The case index / listing table

**Why:** these all have exact, single correct answers computable from the
data. Asking an LLM to count or aggregate risks silent arithmetic errors that
are hard to catch downstream, for zero benefit — Python's `groupby().size()`
is both cheaper and provably correct. This is the single rule the challenge
brief states matters most, and it's why `analyze.py` contains no LLM calls at
all.

**AI (LLM), never deterministic code:**
- Turning a JSON packet of already-final numbers into fluent, section-scoped,
  regulatory-toned prose
- Deciding *how* to phrase an observation without turning it into a
  conclusion (e.g. "reports of X increased from N to M" vs. "X is an emerging
  signal") — this is a judgment call about register and epistemic caution
  that a template alone does badly

**Why:** this is squarely a language task (structuring facts into readable,
appropriately-hedged prose), which is what LLMs are actually good at, and
squarely not an analysis task, which is what they're unreliable at. The
system prompt's five hard rules exist specifically to keep the model in its
lane — see `prompts/README.md`.

**Offline fallback:** `llm.py` also contains a template-based generator that
runs when no API key is available for the selected provider (or the call
fails for any reason). It pulls from *the same*
`approved_analysis` dict an LLM call would receive, so it's equally grounded
by construction — it just isn't fluent, natural-language prose. This exists
so the pipeline is runnable and verifiable without requiring reviewers to
provision an API key, and its use is always labeled in the report header
("Generation source: template fallback...") so it's never mistaken for model
output.

---

## Context engineering — what belongs where

See `prompts/README.md` for the full worked example. Summary: the system
instruction carries only identity + the five grounding rules and is shared,
unmodified, across every section and both report types (`PADER`,
`PSUR_LITE`). Everything section-specific — which numbers, what to cover, word
count, section-specific caveats — is assembled per call in
`context_builder.py`, so each LLM call sees roughly 400-700 tokens of
already-final data, never the 1,068-row CSV and never another section's data.

---

## How the system stays grounded

Three layers, not one:

1. **Structural** — the packet passed to the model IS the allowed content
   (`approved_analysis`). There's no raw data available to hallucinate from
   even if the model tried, because it was never given the CSV.
2. **Instructional** — the system prompt's five hard rules explicitly forbid
   computing, estimating, or stating unsupported conclusions, and require
   every numeric claim to trace to a specific field.
3. **Verifiable, after the fact** — `eval_grounding.py` mechanically extracts
   every number from generated text and checks it against the flattened
   values (and dict keys, e.g. age-group labels, monthly buckets) of that
   section's `approved_analysis`. It also flags a short list of banned
   conclusion phrases. On the current run: **6 of 7 sections pass with zero
   unexplained numbers.** The one flag it raised (`narrative_summary`,
   number "5", from "Reporting spanned 5+ countries") is a real, honest
   finding — that figure is `len(top_countries)` computed at render time in
   the fallback template rather than a value stored in `analysis.json`
   itself. It's still correct and derived from real data, but it demonstrates
   the checker catching something a literal "is this number IN the JSON"
   check should flag rather than silently pass. Included here on purpose,
   rather than hidden, as evidence the check does something.

---

## Human control

Two explicit approve/flag gates, both logged to `output/review_log.json`
with a timestamp and reviewer note:

1. **Analysis-level** (`human_review.review_analysis`) — before any LLM call,
   a reviewer sees the top-line numbers and approves or flags them. Flagging
   halts the pipeline before any section is generated — catching a wrong
   dedup rule or date-window mistake here is much cheaper than catching it
   after seven sections of prose already reference it.
2. **Section-level** (`human_review.review_section`) — after generation, a
   reviewer sees each section's actual text and approves or flags it
   independently. **Flagged sections are never silently dropped** —
   `report_builder.py` renders an explicit "PENDING HUMAN REVIEW" placeholder
   in their place, so a reader always knows the report's review status at a
   glance rather than getting a shorter report with no explanation.

`--auto` bypasses the interactive prompts for demo/CI purposes (auto-approving
everything) but does not remove the gate from the code path — every run still
produces a `review_log.json` recording that a decision was made and how.

---

## How would you evaluate this at scale (1,000 reports, not one)

What's implemented now (`eval_grounding.py`): automated, per-report,
zero-cost grounding checks — number traceability and banned-phrase detection.
Cheap enough to run on every one of 1,000 generated reports and surface only
the flagged handful for human attention, rather than requiring a human to
re-read all 1,000.

What I'd add next, roughly in priority order:
1. **Section completeness / schema check** — did every expected section get
   generated and reviewed, none silently missing (already partially covered
   by report_builder's PENDING placeholder, but not yet asserted at the batch
   level across many reports).
2. **LLM-judge rubric scoring** — a second model call, on a sample (not all
   1,000, for cost), scoring each section against a short rubric (tone,
   appropriate hedging, no scope creep into interpretation) — this catches
   *quality* problems the regex-based grounding check structurally can't
   (it can tell a number is real; it can't tell a sentence is well-written or
   subtly over-claims without introducing a new number).
3. **Stratified human spot-audit** — sample N reports per reporting-period /
   product-size stratum for full human read-through, tracked over time so
   drift in fallback quality or prompt regressions get caught even between
   scheduled full audits.
4. **Golden-report regression set** — a handful of hand-approved past
   reports whose `analysis.json` is fixed as a snapshot; re-running generation
   against the same snapshot and diffing output flags unintended prompt or
   model-version drift.

---

## Known limitations

- **Fallback fluency.** Without an API key, section text is template-based
  and reads noticeably more mechanical than what a live model produces
  (visible in `output/report_output.md` as shipped — no key was available in
  the environment this was built in). The grounding guarantees hold either
  way; only prose quality differs. I'd want to verify the live-model path
  against a real key before treating this as production-ready.
- **Version 1 is a partial implementation, not a finished one** (see
  `version1/generate_report.py` docstring for specifics). `report_types.json`
  correctly drives section *selection and ordering* for a second report type
  (`PSUR_LITE`) through unmodified `src/` code — that part is real and
  tested. What's still a stub: `analyses_required` in the config is
  descriptive only, not enforced (nothing currently blocks a section from
  requesting data it doesn't declare); section instructions in
  `context_builder.py` are still PADER-flavored text reused as-is for
  PSUR_LITE rather than genuinely per-report-type; and a report type needing
  data this dataset doesn't have (e.g. PSUR's benefit-risk framing needs
  exposure/denominator data) isn't handled — it would need a new analysis
  function, not just new config, which is an honest limit on how far
  "configuration, not code" goes.
- **Multi-row cases are collapsed by first-row-wins** for scalar fields
  (country, sex, age) when a case spans more than one raw row (62 of 1,024
  cases). This dataset's multi-row cases appear to carry the same
  demographic values across their rows in the rows I spot-checked, but I
  did not exhaustively verify that for all 62 — a real deployment should
  assert consistency here rather than silently trust it.
- **Reaction outcome/reaction count mismatch (6 rows)** is handled
  defensively (pad/truncate) rather than by tracing the actual source of the
  misalignment — acceptable for a synthetic exercise dataset, not for a real
  pharmacovigilance system.
- **No expectedness (labelled/unlabelled) analysis** — correctly out of scope
  per `PADER_Starter_Guide.md` Appendix B (no product label supplied), but
  worth restating: the reference sample document includes an "unlabelled
  Preferred Terms" case-narrative section this system does not attempt,
  because the input data to support it wasn't provided for this exercise.
- **Grounding evaluator is number-matching only.** It cannot catch a
  sentence that uses real numbers but draws an unsupported conclusion from
  them without introducing a new number (e.g. reordering true facts to imply
  causation) — that class of error needs the LLM-judge layer described above,
  not yet built.
- **No versioning/evidence-tracing UI** — `analysis.json` and
  `review_log.json` contain the raw material for both (every number has a
  fixed origin, every review has a timestamp), but there's no click-a-
  sentence-see-the-data interface built on top of them here.

---

## Models used

Default provider: **Gemini** (`gemini-2.0-flash`, via `GENAR_PROVIDER=gemini`,
the default), chosen because Google AI Studio issues free API keys with no
card required in most regions — https://aistudio.google.com/apikey. Anthropic
(`claude-sonnet-4-5-20250929`) and Groq (`llama-3.3-70b-versatile`) are also
supported via `GENAR_PROVIDER` for anyone with a key on those platforms
instead. See `src/llm.py::DEFAULT_MODELS` for the exact model IDs and
`GENAR_MODEL` to override.

The current `output/report_output.md` was produced using the offline fallback path.
To regenerate with live model output, set a `GEMINI_API_KEY` or other provider key
and re-run `python main.py --auto`.

---

## Project structure

```
README.md                    ← this file
architecture.md               ← diagram + component table
src/
  parse.py                    ← load, validate, dedupe, explode reactions
  analyze.py                  ← every deterministic computation
  context_builder.py          ← system instruction + per-section packet builders
  llm.py                      ← Anthropic API call + offline fallback
  human_review.py             ← approve/flag gate, both levels
  report_builder.py           ← assembles final Markdown from approved sections
  eval_grounding.py           ← automated number-traceability + banned-phrase checker
  main.py                     ← orchestrates the full v0 pipeline
prompts/README.md             ← system instruction + a real worked packet example
version1/
  report_types.json           ← PADER + PSUR_LITE section configs
  generate_report.py          ← config-driven generator reusing src/ unmodified
output/                       ← generated on run: analysis.json, report_output.md, etc.
```
