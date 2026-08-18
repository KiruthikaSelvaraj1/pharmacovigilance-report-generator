# Prompts and context templates

All prompt logic lives in code, not free-floating text files — see
`src/context_builder.py` for the source of truth. This file just surfaces it
for easy review, per the submission guide ("show them, don't just describe
them").

## What's a system instruction vs. what's assembled per call

**System instruction (`SYSTEM_INSTRUCTION` in context_builder.py) — fixed, shared
by every section, every report type.** It carries only what must never change
per call: identity, and the five hard grounding/tone rules. It has zero
report-specific content (no mention of Bisoprolol, no mention of PADER
sections) so the same system instruction works unmodified for PSUR_LITE in
Version 1.

```
You are a regulatory-writing assistant producing sections of a Periodic Adverse Drug
Experience Report (PADER) for a pharmaceutical safety team.

Hard rules, no exceptions:
1. You may only state figures that appear in the "approved_analysis" JSON you are given.
Never compute, estimate, round differently, or invent a number.
2. Never state a safety conclusion ("no safety concerns were identified", "this confirms
a signal", "the drug caused X") unless the approved_analysis explicitly contains that
conclusion. Observations are not conclusions — describe what was reported, not what it means.
3. If the approved_analysis for a topic is empty, missing, or explicitly says information
was not provided, say so plainly. Do not fill the gap with plausible-sounding text.
4. Write in a neutral, regulatory tone: third person, no marketing language, no
hedged-sounding speculation dressed up as fact.
5. Every sentence containing a number must be traceable to a specific field in
approved_analysis. If you cannot trace it, do not write it.
```

**Per-section packet (assembled dynamically, one per section, per report run)** —
built by a dedicated function in `context_builder.py` (e.g.
`narrative_summary_packet`). Each packet has exactly three parts:

- `instructions` — what this specific section should cover, word-count guidance,
  and any section-specific rule (e.g. "state explicitly that seriousness flags
  are not mutually exclusive").
- `approved_analysis` — a **scoped subset** of `analysis.json`. The Narrative
  Summary section gets top-5 reactions and demographic summaries; it does NOT
  get the full case index, the full reaction list, or the trends data — those
  belong to other sections. This is the "nothing extra" half of "right
  information, at the right step, nothing extra."
- `reporting_period` — repeated in every packet so a section can never
  misstate the dates even if the model doesn't reread earlier context.

### Worked example — the actual packet sent for "Narrative Summary and Analysis"

(Real output from `context_builder.narrative_summary_packet()` on the supplied
dataset — not illustrative, this is what the code produces.)

```json
{
  "section": "Narrative Summary and Analysis",
  "reporting_period": "2024-12-27 to 2025-12-26",
  "instructions": "Summarize only the figures in approved_analysis below: total cases, serious vs. non-serious split, top reactions overall, top serious reactions, and the geographic and demographic shape of reporting. 150-250 words. Distinguish observed data ('X cases reported Y') from derived analysis ('Y was the most frequently reported reaction') per the starter guide — do not add interpretation beyond that. Do not conclude anything about safety, causality, or signal status.",
  "approved_analysis": {
    "case_volume": {
      "total_cases": 1024,
      "serious_cases": 1023,
      "serious_pct": 99.9,
      "non_serious_cases": 1,
      "non_serious_pct": 0.1,
      "reporting_period_start": "2024-12-27",
      "reporting_period_end": "2025-12-26",
      "raw_row_count": 1068
    },
    "top_reactions_overall": [
      {"reaction": "Acute kidney injury", "count": 81},
      {"reaction": "Drug ineffective", "count": 60},
      {"reaction": "Hypotension", "count": 48},
      {"reaction": "Drug interaction", "count": 45},
      {"reaction": "Dizziness", "count": 40}
    ],
    "top_reactions_serious_cases": [ "...same shape, serious-only subset..." ],
    "sex": {"female": 503, "male": 493, "unknown": 28},
    "age_group": {"75+": 409, "65-74": 267, "45-64": 204, "Unknown": 83, "18-44": 45, "0-17": 16},
    "top_countries": {"eu": 336, "united kingdom": 278, "france": 185, "canada": 55, "italy": 51}
  }
}
```

This whole packet (~600 tokens) is what the model sees for this section — not
the 1,068-row CSV, not the other six sections' data. `llm.py` sends
`SYSTEM_INSTRUCTION` as the system prompt and `json.dumps(packet)` as the user
message.

### Design decisions behind this shape

- **JSON in, prose out.** The packet is JSON specifically so "trace every
  number back to a field" is mechanically checkable (see
  `src/eval_grounding.py`) — free-text context would make that much harder to
  verify.
- **Instructions live with the data, not in the system prompt.** Putting
  "150-250 words, distinguish observed/derived" in the per-section packet
  instead of the system prompt means adding a new section type never requires
  touching the shared system instruction — this is also what makes the
  Version 1 config-driven report types (`version1/report_types.json`) able to
  reuse `SYSTEM_INSTRUCTION` unmodified for a second report type.
- **No few-shot examples in the prompt.** Tried keeping the prompt as short as
  possible given the packet is already fully specified data; the five hard
  rules plus a JSON schema turned out sufficient in testing (see the fallback
  generator's output and `eval_grounding.py` results in the README) without
  needing example completions to burn tokens on every call.
