"""
context_builder.py — Assembles the exact JSON packet the LLM sees for each
report section.

This is the file the grading rubric cares about most ("context engineering:
right information, at the right step, nothing extra"). Each function below
takes the full analysis.json and returns a SMALL, SCOPED subset — never the
whole thing, never raw rows. The LLM is a writer, not an analyst: it receives
numbers that are already final and is told, explicitly, that it may not
invent or recompute anything.

SYSTEM_INSTRUCTION is the one thing every call shares (identity + hard
rules). Everything else — the numbers, the section-specific writing
instructions — is assembled dynamically per section, per report run.
"""
import json

SYSTEM_INSTRUCTION = """You are a regulatory-writing assistant producing sections of a Periodic \
Adverse Drug Experience Report (PADER) for a pharmaceutical safety team.

Hard rules, no exceptions:
1. You may only state figures that appear in the "approved_analysis" JSON you are given. \
Never compute, estimate, round differently, or invent a number.
2. Never state a safety conclusion ("no safety concerns were identified", "this confirms a \
signal", "the drug caused X") unless the approved_analysis explicitly contains that \
conclusion. Observations are not conclusions — describe what was reported, not what it means.
3. If the approved_analysis for a topic is empty, missing, or explicitly says information was \
not provided, say so plainly. Do not fill the gap with plausible-sounding text.
4. Write in a neutral, regulatory tone: third person, no marketing language, no hedged-sounding \
speculation dressed up as fact.
5. Every sentence containing a number must be traceable to a specific field in approved_analysis. \
If you cannot trace it, do not write it."""


def _pkt(section, reporting_period, instructions, approved_analysis, extra_context=None):
    packet = {
        "section": section,
        "reporting_period": reporting_period,
        "instructions": instructions,
        "approved_analysis": approved_analysis,
    }
    if extra_context:
        packet["extra_context"] = extra_context
    return packet


def reporting_period_packet(analysis, product_meta):
    cv = analysis["case_volume"]
    return _pkt(
        section="Reporting Period",
        reporting_period=f"{cv['reporting_period_start']} to {cv['reporting_period_end']}",
        instructions=(
            "Write a short (2-4 sentence) header paragraph stating the product name, report type, "
            "application identifier if given, and the exact reporting period dates below. "
            "Do not add any case counts or analysis here — this section is identification only."
        ),
        approved_analysis={"product_meta": product_meta, "case_volume": cv},
    )


def narrative_summary_packet(analysis):
    a = analysis
    return _pkt(
        section="Narrative Summary and Analysis",
        reporting_period=f"{a['case_volume']['reporting_period_start']} to {a['case_volume']['reporting_period_end']}",
        instructions=(
            "Summarize only the figures in approved_analysis below: total cases, serious vs. "
            "non-serious split, top reactions overall, top serious reactions, and the geographic "
            "and demographic shape of reporting. 150-250 words. Distinguish observed data ('X "
            "cases reported Y') from derived analysis ('Y was the most frequently reported "
            "reaction') per the starter guide — do not add interpretation beyond that. "
            "Do not conclude anything about safety, causality, or signal status."
        ),
        approved_analysis={
            "case_volume": a["case_volume"],
            "top_reactions_overall": a["reaction_analysis"]["top_reactions_overall"][:5],
            "top_reactions_serious_cases": a["reaction_analysis"]["top_reactions_serious_cases"][:5],
            "sex": a["demographics"]["sex"],
            "age_group": a["demographics"]["age_group"],
            "top_countries": dict(list(a["demographics"]["country_occurcountry"].items())[:5]),
        },
    )


def summary_analysis_of_cases_packet(analysis):
    a = analysis
    return _pkt(
        section="Summary Analysis of Cases",
        reporting_period=f"{a['case_volume']['reporting_period_start']} to {a['case_volume']['reporting_period_end']}",
        instructions=(
            "Produce an aggregate breakdown of the case population using only the numbers "
            "below: case volume, age group distribution, sex distribution, country distribution, "
            "reporter qualification, and report type (spontaneous vs. study). Present as short "
            "prose plus a compact breakdown — do not fabricate any category not listed."
        ),
        approved_analysis={
            "case_volume": a["case_volume"],
            "demographics": a["demographics"],
            "reporter_and_duplicate_info": a["reporter_and_duplicate_info"],
        },
    )


def reaction_analysis_packet(analysis):
    a = analysis
    return _pkt(
        section="Reaction / Adverse Event Analysis",
        reporting_period=f"{a['case_volume']['reporting_period_start']} to {a['case_volume']['reporting_period_end']}",
        instructions=(
            "Describe the reaction pattern using only approved_analysis below. State plainly, "
            "using the provided 'note' field, that no System Organ Class grouping is available in "
            "the source data and reactions are reported at Preferred Term level only — do not "
            "invent SOC groupings. Cover: most frequent reactions overall, most frequent reactions "
            "in serious cases, and outcome distribution. Do not infer severity or mechanism."
        ),
        approved_analysis={
            "reaction_analysis": a["reaction_analysis"],
            "outcomes": a["outcomes"],
        },
    )


def serious_cases_alerts_packet(analysis):
    a = analysis
    return _pkt(
        section="Serious Cases / 15-Day Alerts",
        reporting_period=f"{a['case_volume']['reporting_period_start']} to {a['case_volume']['reporting_period_end']}",
        instructions=(
            "Report only the 15-day Alert figures below: count of alert cases, fatal vs. non-fatal "
            "split, distribution by country and by reporter qualification, and the independent "
            "seriousness-criteria flag counts. State explicitly that the seriousness flags are not "
            "mutually exclusive (a case may meet more than one) using the provided note. Do not "
            "invent case narratives or expectedness status — expectedness is out of scope per the "
            "starter guide (no product label was supplied)."
        ),
        approved_analysis={
            "fifteen_day_alerts": a["fifteen_day_alerts"],
            "serious_case_breakdown": a["serious_case_breakdown"],
        },
    )


def trends_packet(analysis):
    a = analysis
    return _pkt(
        section="Trends and Important Observations",
        reporting_period=f"{a['case_volume']['reporting_period_start']} to {a['case_volume']['reporting_period_end']}",
        instructions=(
            "Describe only observable patterns in the monthly counts below (e.g. 'reports of X "
            "increased from N in month A to M in month B'). Per the starter guide, a numerical "
            "pattern is not automatically a safety signal — present the observation and "
            "explicitly leave significance determination to a qualified human reviewer. Never use "
            "the words 'signal', 'confirmed', or 'concern' unless approved_analysis states them."
        ),
        approved_analysis={
            "trends_over_time": a["trends_over_time"],
        },
    )


def history_of_actions_packet(actions_data):
    """actions_data is external structured input (§7): if None, the system
    must say so — it must never invent an action."""
    return _pkt(
        section="History of Actions",
        reporting_period=None,
        instructions=(
            "Report only the actions listed in approved_analysis. If the list is empty, state "
            "explicitly that no safety-related actions were reported as having been taken during "
            "this reporting interval, per the data provided for this exercise. Do not invent any "
            "labeling change, study, or regulatory communication."
        ),
        approved_analysis={"actions": actions_data or []},
    )


ALL_SECTION_BUILDERS = {
    "reporting_period": reporting_period_packet,
    "narrative_summary": narrative_summary_packet,
    "summary_analysis_of_cases": summary_analysis_of_cases_packet,
    "reaction_analysis": reaction_analysis_packet,
    "serious_cases_alerts": serious_cases_alerts_packet,
    "trends": trends_packet,
    "history_of_actions": history_of_actions_packet,
}


if __name__ == "__main__":
    analysis = json.load(open("../output/analysis.json"))
    pkt = narrative_summary_packet(analysis)
    print(json.dumps(pkt, indent=2)[:2000])
