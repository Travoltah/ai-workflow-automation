"""The usage report holds counts and settings only, and the issue links carry it intact."""
from urllib.parse import parse_qs, urlparse

import feedback

STATS = {
    "mode": "own", "llm_provider": "anthropic", "triage_model": "claude-haiku-5-5", "analysis_model": "claude-opus-5-5",
    "jira_enabled": True, "slack_enabled": False, "markets": ["ZA", "EU"], "watch_markets": ["US"], "days_since_first_run": 12,
    "controls_total": 41, "controls_own": 3, "controls_by_framework": {"GDPR": 20, "EU AI Act": 18},
    "sources_active": 6, "sources_catalogue": 5, "sources_own": 1, "sources_failing": 0, "sources_by_method": {"rss": 5, "html_page": 1},
    "runs_30d": 12, "changes_30d": 9, "relevant_30d": 4, "cost_30d": 0.734, "briefs_analysed": 3, "briefs_flagged": 1,
    "approved": 2, "dismissed": 1, "useful": {"yes": 2, "partly": 1},
    # identifying details that must never reach the report:
    "recent_ratings": [{"title": "Secret consultation", "review_note": "ask Jane", "reviewed_by": "Jane Doe"}],
}


def test_usefulness_counts_partly_as_half():
    assert feedback.usefulness({"yes": 2, "partly": 1, "no": 1}) == {"yes": 2, "partly": 1, "no": 1, "rated": 4, "useful_pct": 62}
    assert feedback.usefulness({})["useful_pct"] is None


def test_report_has_counts_and_no_identifying_details():
    report = feedback.build_report(STATS)
    text = feedback.report_text(report)
    for secret in ("Secret consultation", "Jane", "ask"):
        assert secret not in text
    assert report["markets"] == {"operating": ["EU", "ZA"], "watching": ["US"]}
    assert report["last_30_days"]["cost_usd"] == 0.73
    assert report["briefs"]["rated_useful"]["useful_pct"] == 83
    assert report["models"] == ["claude-haiku-5-5", "claude-opus-5-5"]


def test_issue_links_prefill_the_forms():
    report = feedback.build_report(STATS)
    q = parse_qs(urlparse(feedback.usage_issue(report, "acme/tracker")).query)
    assert urlparse(feedback.usage_issue(report, "acme/tracker")).path == "/acme/tracker/issues/new"
    assert q["template"] == ["reg-tracker-usage-report.yml"] and q["report"] == [feedback.report_text(report)]
    q = parse_qs(urlparse(feedback.install_issue(report)).query)
    assert "41 controls" in q["setup"][0] and q["template"] == ["reg-tracker-install-report.yml"]


def test_overlong_link_is_refused():
    assert feedback.issue_url("a/b", "t.yml", "x", {"report": "y" * 9000}) is None
