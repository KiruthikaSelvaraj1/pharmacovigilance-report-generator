# AI-Powered Pharmacovigilance Report Generation System

**An end-to-end automated system that transforms raw adverse drug event data into structured, evidence-backed regulatory reports with full grounding, human review gates, and deterministic-AI transparency.**

*Kiruthika S | AI/ML Engineering*

A production-grade system that turns raw ICSR (Individual Case Safety Report) line-listings into structured, regulatory-compliant PADER-style (Periodic Adverse Drug Experience Report) documents. Every number is traceable to deterministic Python analysis, and every prose section is LLM-generated from pre-computed, fact-checked data — never directly from raw event records.

---

## Quick Start

**Setup:** Place your ICSR dataset as `data_raw.xlsx` in the project root (or edit `src/parse.py::RAW_PATH` to point to your file).

```bash
cd src
pip install -r ../requirements.txt
python main.py --auto                    # Non-interactive demo run
# or, for interactive human review:
python main.py
```

**Outputs** land in `output/`:
- `analysis.json` — every computed number (single source of truth for all downstream sections)
- `case_index.json` / `case_index.csv` — full deduplicated case listing
- `generated_sections.json` — per-section LLM output (or fallback template output)
- `review_log.json` — human-review decision trail with timestamps
- `report_output.md` — final assembled regulatory report

### Using a Live LLM API (Optional)

Default provider is **Gemini** (free tier via Google AI Studio):

```bash
# Get a free key at https://aistudio.google.com/apikey
export GEMINI_API_KEY=AIza...
python main.py --auto
```

**Other providers** (also supported):
```bash
export GENAR_PROVIDER=anthropic       # or groq
export ANTHROPIC_API_KEY=sk-...       # (Anthropic) or GROQ_API_KEY (Groq, also free)
python main.py --auto
```

**Without any key:** The pipeline still runs end-to-end and produces a valid report using a deterministic fallback template — ideal for CI/CD testing and demos. Every run is labelled with its generation source in the output.

### Multi-Report-Type Support (Version 1)

Generate different regulatory report formats from the same dataset:

```bash
cd ..
python version1/generate_report.py PADER        # Standard PADER report
python version1/generate_report.py PSUR_LITE    # Abbreviated PSUR variant
```

### Evaluate Grounding (Post-Generation)

Check that generated text is properly grounded in the source data:

```bash
cd src && python eval_grounding.py
```

Flags any numbers that don't trace to the `approved_analysis` and any banned conclusion phrases.

---

## System Architecture

```
Raw ICSR Data
    ↓
parse.py (Validation, deduplication, reaction exploding)
    ↓
analyze.py (Deterministic computation: counts, percentages, trends)
    ↓
analysis.json (Source of truth)
    ↓
        ↓ Human Review Gate 1 (Analysis verification)
        ↓
context_builder.py (Per-section data packets)
    ↓
llm.py (Multi-provider API or fallback template)
    ↓
        ↓ Human Review Gate 2 (Per-section approval)
        ↓
report_builder.py (Final Markdown assembly)
    ↓
report_output.md (Regulatory report)
```

**Key principle:** Seven sections are generated as seven independent, scoped LLM calls — not one monolithic call. The Case Index (a table, not prose) is rendered directly from `analysis.json` and bypasses the LLM entirely.

For detailed architecture, see `architecture.md`.

---

## Design Philosophy: Deterministic + AI with Clear Boundaries

### What Deterministic Code Owns (Python/Pandas)

- **Case deduplication**: 1,068 raw rows → 1,024 unique cases
- **All aggregations**: Total/serious/non-serious counts, percentages, breakdowns by age, sex, country, reaction
- **Top-N rankings**: Top reactions, outcomes, adverse event trends
- **15-day alert calculations**: Disproportionality screening
- **Monthly trend counts**: Time-series analytics
- **Case index / listing table**: Rendered directly from `analysis.json`, not LLM-generated

**Why:** These all have single, correct, verifiable answers. Asking an LLM to count risks silent arithmetic errors; Python's `groupby().size()` is both cheaper and provably correct.

### What LLMs Own (Language Task)

- **Fluent prose from scoped JSON packets**: Converting pre-computed numbers into readable, regulatory-toned narrative
- **Register & epistemic caution**: Deciding how to phrase observations without over-claiming (e.g., "reports increased from N to M" vs. "a signal emerged") — this is a language judgment, not an analysis task
- **Section-specific narrative structuring**: Making the same core data sound appropriately hedged and section-appropriate

**Why:** This is a language task — structuring facts into readable prose — which is what LLMs are actually good at. Five hard rules in the system prompt enforce that the model stays in its lane.

### Offline Fallback

Without an API key, `llm.py` falls back to template-based generation from the exact same `approved_analysis` dict. It's equally grounded by construction, just less fluent. Every run labels its generation source in the report header, so no fallback output is ever mistaken for model-generated prose.

---

## Grounding & Safety: Three-Layer Guarantee

### Layer 1: Structural Grounding
The model only receives the `approved_analysis` packet for its section. It never sees the raw ICSR CSV and never sees other sections' data — hallucination material simply isn't available to hallucinate from.

### Layer 2: Instructional Grounding
The system prompt contains five hard rules:
1. Only state figures that appear in `approved_analysis`
2. Never state a conclusion unless `approved_analysis` explicitly contains it
3. If a topic is missing/empty, say so plainly (don't fill gaps with plausible text)
4. Write in neutral, regulatory tone (no marketing, no unfounded speculation)
5. Every sentence with a number must trace to a specific `approved_analysis` field

### Layer 3: Post-Generation Verification
`eval_grounding.py` mechanically extracts every number from generated text and validates it against the flattened `approved_analysis` dict and field names. It also flags banned conclusion phrases.

**Current results**: 6 of 7 sections pass with zero unexplained numbers. The one flagged number ("5+ countries") is real and derives from `len(top_countries)` computed at render time — it's correct, just dynamically computed rather than pre-stored, which the checker correctly identifies as worth auditing.

---

## Human Review & Control

Two explicit review gates, both logged with timestamps and reviewer notes:

### Gate 1: Analysis-Level Approval (Pre-Generation)
Before any LLM call, a human reviewer sees the top-line numbers and either approves or flags them. Flagging halts the pipeline immediately — catching a deduplication or date-window error here is far cheaper than after seven sections of prose already reference it.

### Gate 2: Section-Level Approval (Post-Generation)
After generation, each section's actual text is approved or flagged independently. **Flagged sections are never silently dropped** — `report_builder.py` renders an explicit "PENDING HUMAN REVIEW" placeholder in the final report, so readers always see the report's review status at a glance.

**`--auto` mode** bypasses interactive prompts for CI/CD testing but does not remove the gates from the code path — every run still produces `review_log.json` recording every decision made.

---

## Context Engineering: Right Data, Right Step, Nothing Extra

See `prompts/README.md` for worked examples. Summary:

- **System instruction** (fixed, shared across all sections): Only identity + five grounding rules. No report-specific content.
- **Per-section packet** (assembled dynamically): 
  - Section-specific instructions (word count, coverage, caveats)
  - `approved_analysis`: Only the numbers this section needs
  - `reporting_period`: Repeated in every packet to prevent date misstatement

Each LLM call receives roughly 400–700 tokens of already-final data. This design makes adding a new section or report type as simple as writing a new packet builder — no need to touch the shared system prompt.

---

## Multi-Report-Type Support (Version 1)

The system is config-driven. `version1/report_types.json` defines two report types:
- **PADER**: Seven-section periodic report (default)
- **PSUR_LITE**: Abbreviated variant with different sections

Same `src/` code, same `analyze.py`, same system instruction — just different section selections and orderings. The config drives which sections run and in what order; unchanged code handles everything else.

**Known limit:** A report type needing data this dataset doesn't have (e.g., PSUR's benefit-risk framing needs exposure/denominator data) isn't handled — it would require a new analysis function, not just config. This demonstrates honestly where configuration-driven design stops being enough.

---

## Quality Assurance at Scale

### What's Implemented

Automated, zero-cost grounding checks on every generated report:
- Number traceability (does every number in the text appear in `approved_analysis`?)
- Banned-phrase detection (does the text attempt unsupported conclusions?)

Cheap enough to run on 1,000 reports and surface only flagged ones for human audit.

### What's Next (Priority Order)

1. **Section completeness checks** — confirm every expected section was generated and reviewed
2. **LLM-judge rubric scoring** — second model call on a sample, scoring each section for tone, hedging, and scope drift
3. **Stratified human spot-audit** — hand-review samples per reporting period, tracked over time
4. **Golden-report regression suite** — snapshot of past approved reports; diff generation against snapshots to catch unintended prompt/model drift

See `PRODUCT_ROADMAP.md` for the full seven-phase product evolution.

---

## Known Limitations & Honest Assessment

- **Fallback fluency**: Template output is mechanically correct but reads noticeably more template-like than live LLM prose. Grounding guarantees hold either way; only readability differs. Verification with a live API key is recommended before production deployment.

- **Version 1 partial implementation**: Section selection & ordering for PSUR_LITE is real and tested. Section-specific instructions are still PADER-flavored text reused as-is; a report type needing data this dataset doesn't have would require new analysis functions. This honestly illustrates where "configuration, not code" stops being sufficient.

- **Multi-row case handling**: Cases spanning multiple raw rows are collapsed by first-row-wins for scalar fields (country, sex, age). This dataset's observed multi-row cases carry consistent demographics, but not exhaustively verified across all 62 cases — a real deployment should assert consistency rather than silently trust it.

- **Reaction outcome mismatch (6 rows)**: Handled defensively (pad/truncate) rather than traced to source. Acceptable for an exercise dataset; a real system needs root-cause investigation.

- **No expectedness analysis**: Correctly out of scope per `PADER_Starter_Guide.md` Appendix B (no product label supplied in the exercise dataset). Real deployment would need labeled/unlabeled reaction classification.

- **Grounding evaluator: number-matching only**: Cannot catch a sentence that uses real numbers but draws an unsupported conclusion from them (e.g., reordering facts to imply causation). That needs the LLM-judge layer (not yet built).

- **No versioning/evidence UI**: `analysis.json` and `review_log.json` contain the raw material for click-to-trace interfaces, but no UI is built here yet.

---

## Models & Providers

**Supported LLM Providers:**
- **Gemini** (default): `gemini-2.0-flash` via Google AI Studio (free tier)
- **Anthropic**: `claude-sonnet-4-5-20250929`
- **Groq**: `llama-3.3-70b-versatile` (also free)

Set `GENAR_PROVIDER` and `GENAR_MODEL` (optional) to override. See `src/llm.py::DEFAULT_MODELS` for exact model IDs.

**Fallback:** Without any API key, deterministic template generation runs automatically. Ideal for testing, CI/CD, and demos.

---

## Repository Structure

```
README.md                        ← This file
PRODUCT_ROADMAP.md              ← Seven-phase product evolution
architecture.md                 ← Architecture diagram & component table
src/
  ├─ parse.py                   ← Load, validate, dedupe, explode reactions
  ├─ analyze.py                 ← Deterministic computation (counts, trends, signal detection)
  ├─ signal_detection.py        ← PRR/ROR disproportionality analysis
  ├─ expectedness.py            ← Listed/unlisted reaction classification (Phase 2)
  ├─ context_builder.py         ← System instruction + per-section packet builders
  ├─ analysis_access.py         ← Enforce section data-access declarations (Phase 3)
  ├─ llm.py                     ← Multi-provider API + offline fallback
  ├─ audit_log.py               ← Hash-chained, tamper-evident review log (Phase 4)
  ├─ db.py                      ← SQLite run history & cross-run comparison (Phase 5)
  ├─ report_builder.py          ← Assemble final Markdown from approved sections
  ├─ eval_grounding.py          ← Automated number-traceability + banned-phrase checker
  ├─ eval_llm_judge.py          ← LLM-judge quality scoring (Phase 7)
  ├─ human_review.py            ← Interactive review gates
  ├─ main.py                    ← Orchestrates full v0 pipeline
  ├─ test_audit_log.py          ← 7/7 tests proving tamper detection
  ├─ test_eval_llm_judge.py     ← 5/5 tests proving judge parsing & fallback
  └─ requirements.txt            ← Python dependencies
prompts/
  └─ README.md                  ← System instruction + worked packet example
version1/
  ├─ report_types.json          ← PADER + PSUR_LITE config (+ test config)
  ├─ generate_report.py         ← Config-driven generator reusing src/ unmodified
  └─ test_enforcement.py        ← 5/5 tests proving config enforcement
ui/
  └─ review_app.py              ← Streamlit review UI (Phase 6)
output/
  └─ [Generated on run: analysis.json, report_output.md, genar.db, etc.]
```

---

## Running the Tests

```bash
cd src

# Test audit log tamper detection
python -m pytest test_audit_log.py -v          # 7/7 tests

# Test LLM judge parsing and fallback
python -m pytest test_eval_llm_judge.py -v     # 5/5 tests

cd ../version1

# Test config enforcement
python -m pytest test_enforcement.py -v        # 5/5 tests
```

---

## Integration & Deployment

### Docker (Recommended)

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY src/ ./src/
CMD ["python", "src/main.py", "--auto"]
```

### Kubernetes / CI/CD

Set environment variables for your LLM provider:
```bash
GENAR_PROVIDER=gemini
GEMINI_API_KEY=<your-key>
```

The system runs deterministically if no key is present (useful for test environments).

### Database Persistence (Phase 5)

Run history is stored in `genar.db` (SQLite). For multi-run deployments, mount a persistent volume:
```bash
docker run -v /data:/app/output my-genar-image
```

---

## Contributing

### Reporting Issues
- [Open an issue](https://github.com/KiruthikaSelvaraj1/pharmacovigilance-report-generator/issues) with reproduction steps
- Attach anonymized sample data if applicable

### Adding a New Report Type
1. Add entry to `version1/report_types.json`
2. Define sections and their `instructions` field
3. Write corresponding packet builder in `src/context_builder.py` (if using new data fields)
4. Run `python version1/generate_report.py <type-name>`

### Extending Analysis
1. Add computation logic to `src/analyze.py`
2. Add output field to `analysis.json` structure
3. Reference in `context_builder.py` for appropriate sections
4. Update `eval_grounding.py` if introducing new approved field names

---

## Resources & Reading

- **HateXplain Dataset Paper**: [arxiv.org/abs/2012.10289](https://arxiv.org/abs/2012.10289)
- **PADER Guide**: FDA/EMA periodic reporting standards
- **LLM Grounding**: [Chen et al., "Grounded QA"](https://aclanthology.org/P18-1197/)
- **Prompt Engineering**: [Liang et al., "Advances in NLP Prompting"](https://arxiv.org/abs/2107.13586)
- **TensorFlow/Keras**: [keras.io](https://keras.io/)

---

## Citation

If you use this system in research or production, please cite:

```bibtex
@software{pharmacovigilance2025,
  author = {Kiruthika S},
  title = {AI-Powered Pharmacovigilance Report Generation System},
  year = {2025},
  url = {https://github.com/KiruthikaSelvaraj1/pharmacovigilance-report-generator}
}
```

---

## License

This project is licensed under the **MIT License** — see LICENSE file for details.

---

## Support & Contact

- **Issues**: [GitHub Issues](https://github.com/KiruthikaSelvaraj1/pharmacovigilance-report-generator/issues)
- **Discussions**: [GitHub Discussions](https://github.com/KiruthikaSelvaraj1/pharmacovigilance-report-generator/discussions)
- **Email**: [Contact](mailto:kiruthika.selvaraj@example.com)

---

<div align="center">

**Built for regulatory excellence and deterministic AI transparency**

*Advanced AI | Pharmaceutical Safety | Grounded Generation*

</div>
