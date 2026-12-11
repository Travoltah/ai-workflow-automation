"""Unit tests for the setup console's validation and the starter libraries (no database, no network).

    docker compose run --rm console python -m pytest -q tests
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import validate  # noqa: E402

LIBRARIES = Path(__file__).resolve().parents[1] / "libraries"
MARKETS = {"EU", "US", "UK", "ZA", "ZW"}


# ── starter libraries ───────────────────────────────────────────────────────
def test_every_starter_library_parses_with_unique_ids_and_a_framework_reference():
    index = json.loads((LIBRARIES / "index.json").read_text(encoding="utf-8"))
    assert {lib["id"] for lib in index} == {"nist-ai-rmf", "eu-ai-act", "gdpr", "iso-42001"}
    all_ids = []
    for lib in index:
        rows, errors = validate.controls_csv((LIBRARIES / lib["file"]).read_bytes(), owner_default="Head of Compliance")
        assert errors == [], (lib["id"], errors)
        assert len(rows) >= 15
        assert all(r["framework"] and r["framework_ref"] for r in rows)
        assert all(r["owner"] == "Head of Compliance" for r in rows)
        all_ids += [r["control_id"] for r in rows]
    assert len(all_ids) == len(set(all_ids)), "IDs must be unique across libraries, so two can be imported together"


def test_starter_libraries_dont_clash_with_the_demo_controls():
    sys.path.insert(0, str(LIBRARIES.parent))
    from store import DEMO_CONTROL_IDS
    for f in LIBRARIES.glob("*.csv"):
        rows, _ = validate.controls_csv(f.read_bytes(), owner_default="x")
        assert not {r["control_id"] for r in rows} & set(DEMO_CONTROL_IDS)


# ── control CSV upload ──────────────────────────────────────────────────────
def test_controls_csv_accepts_excel_export_with_bom_and_extra_spaces():
    raw = ("﻿Control_ID,Name,Description,Domain,Owner\n"
           "dpia ,  Data protection impact assessment , Done before high-risk processing.,Privacy,DPO\n").encode("utf-8")
    rows, errors = validate.controls_csv(raw)
    assert errors == []
    assert rows == [{"control_id": "DPIA", "name": "Data protection impact assessment", "description": "Done before high-risk processing.",
                     "domain": "Privacy", "owner": "DPO", "framework": None, "framework_ref": None}]


def test_controls_csv_rejects_the_whole_file_and_names_every_bad_row():
    raw = ("control_id,name,description,domain,owner\n"
           "OK-1,Fine,Fine control,Privacy,DPO\n"
           "bad id!,Name,Desc,Privacy,DPO\n"
           "OK-1,Dup,Duplicate,Privacy,DPO\n"
           "OK-3,No owner,Desc,Privacy,\n").encode()
    rows, errors = validate.controls_csv(raw)
    assert any(e.startswith("Row 3:") and "control ID" in e for e in errors)
    assert any(e.startswith("Row 4:") and "more than once" in e for e in errors)
    assert any(e.startswith("Row 5:") and "owner" in e for e in errors)


def test_controls_csv_explains_missing_columns_and_wrong_encoding():
    _, errors = validate.controls_csv(b"id,title\nA,B\n")
    assert "missing the column(s): control_id, name, description, domain, owner" in errors[0]
    _, errors = validate.controls_csv("control_id\nDÉ".encode("latin-1"))
    assert "CSV UTF-8" in errors[0]


def test_controls_round_trip_through_export():
    rows, _ = validate.controls_csv((LIBRARIES / "gdpr.csv").read_bytes(), owner_default="DPO")
    again, errors = validate.controls_csv(validate.controls_to_csv(rows).encode())
    assert errors == [] and again == rows


# ── profile, markets ────────────────────────────────────────────────────────
def test_profile_requires_a_market_and_a_real_description():
    _, errors = validate.profile({"name": "Acme", "sector": "Insurance", "markets": [], "description": "short"}, MARKETS)
    assert any("at least one market" in e for e in errors)
    assert any("40 characters" in e for e in errors)


def test_profile_rejects_a_market_that_is_also_watched_and_unknown_codes():
    _, errors = validate.profile({"name": "Acme", "sector": "Insurance", "markets": ["ZA", "KE"], "watch_markets": ["ZA"],
                                  "description": "A motor and health insurer selling online in South Africa."}, MARKETS)
    assert any("KE" in e and "Markets page" in e for e in errors)
    assert any("ZA is both" in e for e in errors)


def test_profile_lists_come_from_lines_or_commas_without_duplicates():
    p, errors = validate.profile({"name": "Acme", "sector": "Insurance", "markets": ["ZA"],
                                  "ai_uses": "claims triage\nchatbot, Chatbot\n\n", "data_types": "health data",
                                  "description": "A motor and health insurer selling online in South Africa."}, MARKETS)
    assert errors == [] and p["ai_uses"] == ["claims triage", "chatbot"]


def test_market_code_and_legal_note():
    _, errors = validate.market({"code": "kenya", "name": "Kenya", "legal_note": "short"})
    assert len(errors) == 2
    m, errors = validate.market({"code": "us-ca", "name": "California",
                                 "legal_note": "The CCPA as amended by the CPRA, enforced by the California Privacy Protection Agency."})
    assert errors == [] and m["code"] == "US-CA"


# ── sources ─────────────────────────────────────────────────────────────────
def source_form(**kw):
    base = {"jurisdiction": "ZA", "regulator": "Information Regulator", "name": "News", "method": "rss",
            "url": "https://inforegulator.org.za/feed/", "config": '{"max_items": 20}', "check_every_hours": "24"}
    return {**base, **kw}


def test_source_valid_rss():
    s, errors = validate.source(source_form(topics="data protection, POPIA"), MARKETS)
    assert errors == [] and s["config"] == {"max_items": 20} and s["topics"] == ["data protection", "POPIA"]


def test_source_config_errors_are_specific():
    _, errors = validate.source(source_form(config='{"max_items": 500, "colour": "red", "ignore_patterns": ["(unclosed"]}'), MARKETS)
    assert any("max_items" in e for e in errors)
    assert any('Unknown source setting "colour"' in e for e in errors)
    assert any("not a valid regular expression" in e for e in errors)
    _, errors = validate.source(source_form(config="{not json"), MARKETS)
    assert any("not valid JSON" in e for e in errors)


def test_index_page_needs_a_link_selector_and_json_api_a_mapping():
    _, errors = validate.source(source_form(method="html_index", config="{}"), MARKETS)
    assert any("link selector" in e for e in errors)
    _, errors = validate.source(source_form(method="json_api", config="{}"), MARKETS)
    assert any("field mapping" in e for e in errors)
    _, errors = validate.source(source_form(method="json_api", config='{"list": ""}'), MARKETS)
    assert errors == []


def test_source_rejects_non_web_urls_and_unknown_markets():
    _, errors = validate.source(source_form(url="file:///etc/passwd", jurisdiction="XX"), MARKETS)
    assert any("URL" in e for e in errors) and any("market" in e for e in errors)


def test_source_code_is_readable_and_unique():
    taken = {"za-information-regulator-news"}
    assert validate.source_code("ZA", "Information Regulator", "News", taken) == "za-information-regulator-news-2"
    assert validate.source_code("UK", "ICO", "Guidance: AI", set()) == "uk-ico-guidance-ai"


# ── settings ────────────────────────────────────────────────────────────────
GOOD = {"triage_model": "claude-haiku-5-5", "analysis_model": "claude-opus-5-5", "max_briefs": "8", "jira_enabled": "on",
        "jira_base_url": "https://acme.atlassian.net/", "jira_project_key": "reg", "jira_issue_type": "Task", "public_url": "http://localhost:5678"}


def test_settings_valid_and_normalised():
    s, errors = validate.settings(GOOD, {"slack_webhook_url": ""})
    assert errors == []
    assert s["jira_base_url"] == "https://acme.atlassian.net" and s["jira_project_key"] == "REG" and s["max_briefs"] == 8


def test_settings_keep_clear_and_check_the_slack_secret():
    current = {"slack_webhook_url": "https://hooks.slack.com/services/T/B/x"}
    s, _ = validate.settings(GOOD, current)
    assert s["slack_webhook_url"] == current["slack_webhook_url"]            # blank field keeps the secret
    s, _ = validate.settings({**GOOD, "slack_clear": "on"}, current)
    assert s["slack_webhook_url"] == ""
    _, errors = validate.settings({**GOOD, "slack_webhook_url": "http://insecure"}, current)
    assert any("Slack" in e for e in errors)


def test_settings_jira_checked_only_when_on():
    _, errors = validate.settings({**GOOD, "jira_base_url": "", "jira_project_key": "1"}, {})
    assert len([e for e in errors if "Jira" in e]) == 2
    _, errors = validate.settings({**GOOD, "jira_enabled": "", "jira_base_url": "", "jira_project_key": ""}, {})
    assert errors == []


def test_settings_reject_bad_model_ids_and_brief_cap():
    _, errors = validate.settings({**GOOD, "triage_model": "Claude Haiku", "max_briefs": "500"}, {})
    assert any("Triage model" in e for e in errors) and any("0 to 50" in e for e in errors)


def test_settings_provider_switch_swaps_suggested_models_only():
    s, errors = validate.settings({**GOOD, "llm_provider": "nvidia"}, {"llm_provider": "anthropic"})
    assert errors == [] and (s["triage_model"], s["analysis_model"]) == ("nvidia/nemotron-3-ultra-550b-a55b", "nvidia/nemotron-3-ultra-550b-a55b")
    custom = {**GOOD, "llm_provider": "nvidia", "triage_model": "meta/llama-3.3-70b-instruct"}
    s, errors = validate.settings(custom, {"llm_provider": "anthropic"})      # a model the person typed is kept
    assert errors == [] and s["triage_model"] == "meta/llama-3.3-70b-instruct"
    _, errors = validate.settings({**GOOD, "llm_provider": "openai"}, {})
    assert any("AI provider" in e for e in errors)
