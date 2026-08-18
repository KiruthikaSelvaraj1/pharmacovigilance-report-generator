"""
llm.py — Thin, provider-agnostic wrapper for section generation.

Supports three providers, selected via GENAR_PROVIDER env var, so this runs
on whichever free API key you can actually get:

  GENAR_PROVIDER=anthropic  (default)  -> needs ANTHROPIC_API_KEY
  GENAR_PROVIDER=gemini                -> needs GEMINI_API_KEY
                                           (free, no card needed in most regions:
                                           https://aistudio.google.com/apikey)
  GENAR_PROVIDER=groq                  -> needs GROQ_API_KEY
                                           (free, no card, fast open-model inference:
                                           https://console.groq.com/keys)

If the selected provider's key is not set, or the call fails for any reason,
this falls back to a deterministic, template-based narrative generator so the
pipeline still runs end-to-end and produces a real, fully-grounded report
without network access. Every fallback sentence is built directly from the
same approved_analysis dict a live call would have received — so even the
fallback path is 100% traceable to the data, just without natural-language
variation. The report header always states which path actually ran (see
report_builder.py) so fallback text is never mistaken for model output.
"""
import os
import json
import requests

PROVIDER = os.environ.get("GENAR_PROVIDER", "gemini").lower()

DEFAULT_MODELS = {
    "anthropic": "claude-sonnet-4-5-20250929",
    "gemini": "gemini-2.5-flash",
    "groq": "llama-3.3-70b-versatile",
}
MODEL = os.environ.get("GENAR_MODEL", DEFAULT_MODELS.get(PROVIDER, ""))


class _NoApiKey(Exception):
    pass


def call_llm(system_instruction: str, packet: dict) -> dict:
    user_content = (
        "Here is the context packet for this section. Follow the instructions and "
        "hard rules exactly.\n\n" + json.dumps(packet, indent=2, default=str)
    )

    try:
        if PROVIDER == "anthropic":
            return _call_anthropic(system_instruction, user_content)
        elif PROVIDER == "gemini":
            return _call_gemini(system_instruction, user_content)
        elif PROVIDER == "groq":
            return _call_groq(system_instruction, user_content)
        else:
            return {"text": _fallback_text(packet), "source": "fallback_unknown_provider", "model": None}
    except _NoApiKey:
        return {"text": _fallback_text(packet), "source": f"fallback_no_api_key_{PROVIDER}", "model": None}
    except Exception as e:
        return {
            "text": _fallback_text(packet),
            "source": f"fallback_after_{PROVIDER}_error",
            "error": str(e),
        }


def _call_anthropic(system_instruction: str, user_content: str) -> dict:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise _NoApiKey()
    import anthropic

    client = anthropic.Anthropic(api_key=api_key)
    resp = client.messages.create(
        model=MODEL,
        max_tokens=1000,
        system=system_instruction,
        messages=[{"role": "user", "content": user_content}],
    )
    text = "".join(b.text for b in resp.content if b.type == "text")
    return {"text": text, "source": "llm_anthropic", "model": MODEL}


def _call_gemini(system_instruction: str, user_content: str) -> dict:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise _NoApiKey()
    # Auth via the x-goog-api-key header (current documented method for both
    # legacy "standard" keys and the newer "auth" keys Google AI Studio issues
    # as of mid-2026) rather than the old ?key= query parameter, which returns
    # 404s for auth-key-type credentials against some model/version combos.
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    body = {
        "system_instruction": {"parts": [{"text": system_instruction}]},
        "contents": [{"role": "user", "parts": [{"text": user_content}]}],
        "generationConfig": {"maxOutputTokens": 1000},
    }
    resp = requests.post(url, headers=headers, json=body, timeout=60)
    resp.raise_for_status()
    data = resp.json()
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    return {"text": text, "source": "llm_gemini", "model": MODEL}


def _call_groq(system_instruction: str, user_content: str) -> dict:
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise _NoApiKey()
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    body = {
        "model": MODEL,
        "max_tokens": 1000,
        "messages": [
            {"role": "system", "content": system_instruction},
            {"role": "user", "content": user_content},
        ],
    }
    resp = requests.post(url, headers=headers, json=body, timeout=60)
    resp.raise_for_status()
    data = resp.json()
    text = data["choices"][0]["message"]["content"]
    return {"text": text, "source": "llm_groq", "model": MODEL}


def _fmt_counts(d: dict, limit=5):
    items = list(d.items())[:limit]
    return ", ".join(f"{k} ({v})" for k, v in items)


def _fallback_text(packet: dict) -> str:
    """Deterministic, template-based section text — used only when no live
    provider call succeeds. Pulls exclusively from packet['approved_analysis']."""
    section = packet["section"]
    a = packet["approved_analysis"]

    if section == "Reporting Period":
        cv = a["case_volume"]
        pm = a.get("product_meta", {})
        return (
            f"Product: {pm.get('product', 'N/A')} | Report Type: {pm.get('report_type', 'PADER')} | "
            f"Reporting Period: {cv['reporting_period_start']} to {cv['reporting_period_end']}."
        )

    if section == "Narrative Summary and Analysis":
        cv = a["case_volume"]
        top = a["top_reactions_overall"]
        top_str = _fmt_counts({r["reaction"]: r["count"] for r in top}, 3)
        return (
            f"During the reporting period ({cv['reporting_period_start']} to {cv['reporting_period_end']}), "
            f"{cv['total_cases']} cases were received, of which {cv['serious_cases']} ({cv['serious_pct']}%) "
            f"were classified as serious and {cv['non_serious_cases']} ({cv['non_serious_pct']}%) as non-serious. "
            f"The most frequently reported reactions (by mention count) were {top_str}. "
            f"Reporting spanned {len(a['top_countries'])}+ countries, with sex distribution: "
            f"{_fmt_counts(a['sex'])}. This summary reflects observed report counts only; no safety "
            f"conclusion is stated beyond what is shown here."
        )

    if section == "Summary Analysis of Cases":
        cv = a["case_volume"]
        d = a["demographics"]
        return (
            f"A total of {cv['total_cases']} unique cases were received during the reporting period, "
            f"comprising {cv['serious_cases']} serious and {cv['non_serious_cases']} non-serious cases. "
            f"Age group distribution: {_fmt_counts(d['age_group'])}. Sex distribution: {_fmt_counts(d['sex'])}. "
            f"Country distribution (top): {_fmt_counts(d['country_occurcountry'])}. "
            f"Reporter qualification: {_fmt_counts(a['reporter_and_duplicate_info']['reporter_qualification'])}."
        )

    if section == "Reaction / Adverse Event Analysis":
        ra = a["reaction_analysis"]
        top = _fmt_counts({r["reaction"]: r["count"] for r in ra["top_reactions_overall"]}, 8)
        top_serious = _fmt_counts({r["reaction"]: r["count"] for r in ra["top_reactions_serious_cases"]}, 5)
        return (
            f"{ra['note']} The most frequently reported reactions overall were: {top}. "
            f"Among serious cases, the most frequently reported reactions were: {top_serious}. "
            f"Outcome distribution across all reaction mentions: {_fmt_counts(a['outcomes']['by_reaction_mention'])}."
        )

    if section == "Serious Cases / 15-Day Alerts":
        fa = a["fifteen_day_alerts"]
        sb = a["serious_case_breakdown"]
        return (
            f"{fa['n_alert_cases']} cases met 15-day Alert / expedited reporting criteria during the "
            f"period, of which {fa['n_fatal']} were fatal and {fa['n_non_fatal']} were non-fatal. "
            f"By country: {_fmt_counts(fa['by_country'])}. By reporter qualification: "
            f"{_fmt_counts(fa['by_reporter_qualification'])}. {sb['note']} Independent criteria counts: "
            f"death={sb['seriousnessdeath']}, life-threatening={sb['seriousnesslifethreatening']}, "
            f"hospitalization={sb['seriousnesshospitalization']}, disabling={sb['seriousnessdisabling']}, "
            f"congenital anomaly={sb['seriousnesscongenitalanomali']}, other={sb['seriousnessother']}."
        )

    if section == "Trends and Important Observations":
        tr = a["trends_over_time"]
        months = list(tr["monthly_case_counts"].items())
        first, last = months[0], months[-1]
        return (
            f"Monthly case volume ranged from {min(v for _, v in months)} to {max(v for _, v in months)} "
            f"cases across the reporting period, from {first[0]} ({first[1]} cases) to {last[0]} ({last[1]} cases). "
            f"First-half vs. second-half case volume: {tr['first_half_period_cases']} vs. "
            f"{tr['second_half_period_cases']}. These are observed reporting-volume patterns only; "
            f"significance determination is left to qualified human review, per the starter guide."
        )

    if section == "History of Actions":
        actions = a.get("actions", [])
        if not actions:
            return (
                "No safety-related actions (e.g. labeling changes, regulatory communications, "
                "risk-minimization measures) were reported as having been taken during this "
                "reporting interval. This reflects the absence of action data supplied for this "
                "exercise, not a determination that no such actions occurred."
            )
        return "Actions taken during the reporting interval: " + "; ".join(str(x) for x in actions)

    if section == "Exploratory Signal Detection (Internal Comparison Only)":
        findings = a.get("notable_findings", [])
        if not findings:
            return (
                "No reaction/subgroup pairs met the conventional PRR/chi-square screening "
                "thresholds for internal-comparison disproportionality analysis in this dataset. "
                f"{a.get('method_note', '')}"
            )
        lines = [a.get("method_note", "")]
        for f in findings[:10]:
            caveat = f" ({f['low_sample_size_caveat']})" if f.get("low_sample_size_caveat") else ""
            lines.append(
                f"{f['reaction']} was disproportionately reported in {f['subgroup_column']}="
                f"{f['subgroup_value']} (PRR={f['prr']}, {f['a_cases_in_subgroup_with_reaction']} "
                f"cases) relative to the rest of the cohort{caveat}."
            )
        lines.append(findings[0]["interpretation_caveat"])
        return " ".join(lines)

    if section == "Expectedness Analysis (Illustrative Label)":
        lu = a.get("label_used", {})
        top = a.get("top_serious_unlisted_reactions", [])
        top_str = ", ".join(f"{r['reaction']} ({r['count']})" for r in top[:5])
        return (
            f"{a.get('caveat', '')} Against this label ({lu.get('product', 'N/A')}, "
            f"{lu.get('label_version', 'N/A')}), {a.get('n_listed_reaction_terms', 0)} reaction "
            f"terms observed in this reporting period were listed and "
            f"{a.get('n_unlisted_reaction_terms', 0)} were unlisted. The most frequently reported "
            f"serious, unlisted reactions were: {top_str}."
        )

    return "[No fallback template defined for this section.]"
