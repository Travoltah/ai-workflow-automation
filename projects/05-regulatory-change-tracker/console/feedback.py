"""Feedback: how useful the briefs are, and an anonymous usage report the organisation can choose to send.

Nothing here contacts anyone. The report is shown in full on the Feedback page; sending it means the person
clicks a link that opens a pre-filled GitHub issue (or copies the text into an email), and can edit it first.
It holds counts and settings only: no organisation name, no people, no URLs, no publication titles, no notes.
Pure functions: no database, no network.
"""
from __future__ import annotations

import json
from urllib.parse import urlencode

VERSION = "0.2.0"
DEFAULT_REPO = "Travoltah/ai-workflow-automation"
MAX_URL = 7500                       # GitHub refuses very long new-issue URLs; the text can still be copied


def usefulness(counts: dict) -> dict:
    """{'yes': 4, 'partly': 1, 'no': 1} -> totals and the share rated useful (yes, or partly at half weight)."""
    yes, partly, no = (int(counts.get(k) or 0) for k in ("yes", "partly", "no"))
    rated = yes + partly + no
    return {"yes": yes, "partly": partly, "no": no, "rated": rated,
            "useful_pct": round(100 * (yes + 0.5 * partly) / rated) if rated else None}


def build_report(stats: dict, version: str = VERSION) -> dict:
    """The anonymous usage report, from store.feedback_stats(). Only whitelisted, non-identifying fields."""
    s = stats
    return {
        "report": "reg-tracker-usage",
        "tracker_version": version,
        "mode": s["mode"],
        "ai_provider": s["llm_provider"],
        "models": sorted({s["triage_model"], s["analysis_model"]}),
        "days_since_first_run": s["days_since_first_run"],
        "markets": {"operating": sorted(s["markets"]), "watching": sorted(s["watch_markets"])},
        "controls": {"total": s["controls_total"], "from_libraries": s["controls_by_framework"],
                     "own": s["controls_own"]},
        "sources": {"active": s["sources_active"], "from_catalogue": s["sources_catalogue"],
                    "added_by_you": s["sources_own"], "by_method": s["sources_by_method"],
                    "failing_now": s["sources_failing"]},
        "last_30_days": {"runs": s["runs_30d"], "changes_detected": s["changes_30d"],
                         "relevant": s["relevant_30d"], "cost_usd": round(float(s["cost_30d"] or 0), 2)},
        "briefs": {"analysed": s["briefs_analysed"], "flagged_by_check": s["briefs_flagged"],
                   "approved": s["approved"], "dismissed": s["dismissed"],
                   "rated_useful": usefulness(s["useful"])},
        "integrations": {"jira": s["jira_enabled"], "slack": s["slack_enabled"]},
    }


def report_text(report: dict) -> str:
    return json.dumps(report, indent=2, sort_keys=False)


def issue_url(repo: str, template: str, title: str, fields: dict) -> str | None:
    """A GitHub new-issue link that opens the issue form with its fields filled in (by field id),
    or None when it would be too long for GitHub (the text can still be copied)."""
    url = f"https://github.com/{repo}/issues/new?" + urlencode({"template": template, "title": title, **fields})
    return url if len(url) <= MAX_URL else None


def usage_issue(report: dict, repo: str = DEFAULT_REPO) -> str | None:
    return issue_url(repo, "reg-tracker-usage-report.yml", f"[reg-tracker] Usage report v{report['tracker_version']}",
                     {"report": report_text(report)})


def install_issue(report: dict, repo: str = DEFAULT_REPO) -> str | None:
    """The install report: did it work for someone who has never spoken to the author? Pre-fills the version and setup."""
    setup = (f"Tracker {report['tracker_version']}, AI provider {report['ai_provider']} ({', '.join(report['models'])}), "
             f"{report['controls']['total']} controls, {report['sources']['active']} active sources, mode {report['mode']}")
    return issue_url(repo, "reg-tracker-install-report.yml", "[reg-tracker] Install report", {"setup": setup})
