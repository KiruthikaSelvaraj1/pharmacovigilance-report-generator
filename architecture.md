# Architecture

```mermaid
flowchart TD
    A[Raw CSV/XLSX\n1,068 rows] --> B[parse.py\nvalidate, dedupe cases,\nexplode multi-reaction cells]
    B --> C[case_df: 1,024 unique cases]
    B --> D[reaction_df: 3,648 reaction mentions]
    C --> E[analyze.py\ndeterministic, exact-answer\ncomputations ONLY]
    D --> E
    E --> F[(analysis.json\nsingle source of truth\nfor every number)]

    F --> G{Human Review Gate 1\napprove analysis.json?}
    G -- flagged --> H[halt, fix analysis code\nor data mapping]
    G -- approved --> I[context_builder.py\nper-section scoped packets:\nnumbers + instructions,\nnever raw rows]

    I --> J1[Section: Reporting Period]
    I --> J2[Section: Narrative Summary]
    I --> J3[Section: Case Summary]
    I --> J4[Section: Reaction Analysis]
    I --> J5[Section: Serious/Alerts]
    I --> J6[Section: Trends]
    I --> J7[Section: History of Actions]

    J1 & J2 & J3 & J4 & J5 & J6 & J7 --> K[llm.py\nAnthropic API call\nper section, system rules\nenforce grounding]
    K -.no API key.-> K2[deterministic fallback\ntemplate — same JSON,\nno network needed]

    K --> L[generated_sections.json]
    K2 --> L

    L --> M{Human Review Gate 2\napprove each section?}
    M -- flagged --> N["PENDING HUMAN REVIEW"\nplaceholder in report]
    M -- approved --> O[report_builder.py\nassembles Markdown]
    N --> O

    F --> P[case_index.json/csv\nfull traceable listing]
    P --> O

    O --> Q[report_output.md\nPADER-style report]

    style E fill:#d4f4dd
    style K fill:#fde2c8
    style G fill:#f4d4d4
    style M fill:#f4d4d4
```

## Component summary

| Component | Type | Role |
|---|---|---|
| `parse.py` | Deterministic | Load, validate, dedupe cases, explode multi-reaction cells |
| `analyze.py` | Deterministic | Every count/percentage/breakdown — the only place numbers are computed |
| `context_builder.py` | Deterministic | Scopes exactly what each section's LLM call receives |
| `llm.py` | AI (+ fallback) | Turns approved numbers into regulatory prose, per section |
| `human_review.py` | Human-in-the-loop | Approve/flag gate at analysis level and section level |
| `report_builder.py` | Deterministic | Assembles approved sections + case index into final Markdown |
| `version1/report_types.json` | Config | Declares section sets per report type (PADER, PSUR_LITE) |

## Why this shape

- **One LLM call per section, not one call for the whole report.** Each call gets a small,
  scoped packet (a few hundred tokens of already-final numbers) instead of the full analysis
  or raw CSV. This is what "context engineering" means in practice for this task — the model's
  job is narrowly "write N sentences about these specific numbers," not "figure out what
  matters in 1,068 rows."
- **No agents, no RAG.** There is nothing to retrieve — the relevant data for each section is
  fully known ahead of time by a human-authored mapping (`context_builder.py`), and there is no
  multi-step tool-use loop the LLM needs to drive. A single structured call per section is the
  simplest thing that satisfies the grounding requirement, so that's what's here.
- **Two review gates, not one.** Analysis-level review catches methodology mistakes (wrong
  dedup, wrong date window) before they propagate into every section. Section-level review
  catches prose mistakes (tone, scope creep into interpretation) that are independent of
  whether the numbers were right.
