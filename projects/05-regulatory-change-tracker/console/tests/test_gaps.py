"""Gap assessment logic that code decides: inventory checks, applicability per system and market, passages, batches,
priority and the crosswalk. Uses the fictional Contoso Pay inventory and documents in console/demo/gaps."""
import datetime as dt
import json
from pathlib import Path

import gaps

DEMO = Path(gaps.__file__).parent / "demo" / "gaps"
MARKETS = {"EU", "UK", "ZA", "ZW", "US", "AU"}
PROFILE_MARKETS = ["ZW", "ZA", "UK", "EU"]
AS_OF = dt.date(2026, 12, 29)


def demo_systems():
    systems, errors = gaps.parse_inventory((DEMO / "inventory.csv").read_text(encoding="utf-8"), MARKETS)
    assert errors == []
    return systems


def requirements():
    return [row for p in gaps.load_packs() for row in gaps.pack_rows(p)]


def applies(rows):
    return {(r["req_id"], r["system_code"]) for r in rows if r["status"] == "applies"}


def test_packs_are_well_formed():
    rows = requirements()
    ids = [r["req_id"] for r in rows]
    assert len(ids) == len(set(ids)), "requirement ids must be unique across packs"
    for r in rows:
        assert r["scope"] in ("organisation", "system")
        assert r["theme"] in gaps.THEMES, r["req_id"]
        assert r["requirement"] and r["title"]
        gaps._check({k: v for k, v in r["applies_if"].items() if k != "any_system"},
                    {"role": "both", "use_category": "other"})      # raises on an unknown condition


def test_inventory_parses_and_rejects_bad_rows():
    systems = demo_systems()
    assert [s["code"] for s in systems] == ["CS-CREDIT", "FRAUD-TX", "SUPPORT-BOT", "KYC-FACE", "HR-CV", "MKT-GEN"]
    credit = systems[0]
    assert credit["markets"] == ["EU", "UK", "ZA", "ZW"] and credit["automated_decisions"] is True
    bad = "code,name,role,markets,personal_data\nX1,Thing,owner,EU;XX,maybe\nX1,Again,deployer,EU,no\n"
    systems, errors = gaps.parse_inventory(bad, MARKETS)
    assert systems == []
    text = " ".join(errors)
    assert "role must be" in text and "XX" in text and "personal_data must be yes or no" in text and "appears twice" in text


def test_jurisdiction_follows_where_each_system_is_used():
    rows = gaps.applicability(requirements(), demo_systems(), PROFILE_MARKETS, AS_OF)
    a = applies(rows)
    # CV screening is used only in Zimbabwe: no EU AI Act requirement applies to it, Zimbabwe's do.
    assert not any(req.startswith(("EUAIA", "GDPR")) for req, code in a if code == "HR-CV")
    assert ("ZW-NOTICE", "HR-CV") in a
    # The marketing assistant is not used in the EU, so the EU AI Act's labelling duty does not apply.
    assert ("EUAIA-50-4-DISCLOSE", "MKT-GEN") not in a


def test_eu_ai_act_risk_tiers_and_roles():
    a = applies(gaps.applicability(requirements(), demo_systems(), PROFILE_MARKETS, AS_OF))
    # Credit scoring is high-risk (Annex III 5(b)); Contoso built it and uses it, so provider and deployer duties apply.
    for req in ("EUAIA-9-RISK-MGMT", "EUAIA-14-OVERSIGHT-DESIGN", "EUAIA-26-OVERSIGHT", "EUAIA-27-FRIA", "EUAIA-86-EXPLAIN"):
        assert (req, "CS-CREDIT") in a, req
    # Fraud detection and biometric verification are excluded from Annex III: no high-risk duties.
    for code in ("FRAUD-TX", "KYC-FACE"):
        assert ("EUAIA-26-OVERSIGHT", code) not in a
        assert ("EUAIA-6-CLASSIFY", code) in a          # but the classification must still be recorded
    # The chatbot is built by Contoso and talks to people: tell them it is AI.
    assert ("EUAIA-50-1-INTERACT", "SUPPORT-BOT") in a


def test_privacy_triggers():
    rows = gaps.applicability(requirements(), demo_systems(), PROFILE_MARKETS, AS_OF)
    a = applies(rows)
    assert ("GDPR-35-DPIA", "KYC-FACE") in a            # biometric data
    assert ("GDPR-35-DPIA", "CS-CREDIT") in a           # automated decisions
    assert ("GDPR-35-DPIA", "FRAUD-TX") not in a
    assert ("GDPR-22-ADM", "CS-CREDIT") in a and ("POPIA-71-ADM", "CS-CREDIT") in a and ("ZW-ADM", "CS-CREDIT") in a
    assert ("GDPR-37-DPO", None) in a                   # triggered by biometric data in the EU
    reason = next(r["reason"] for r in rows if r["req_id"] == "GDPR-37-DPO")
    assert "KYC-FACE" in reason
    na = next(r for r in rows if r["req_id"] == "EUAIA-26-OVERSIGHT" and r["system_code"] == "FRAUD-TX")
    assert na["status"] == "not_applicable" and "excluded from Annex III 5(b)" in na["reason"]


def test_nothing_applies_before_it_takes_effect():
    rows = gaps.applicability(requirements(), demo_systems(), PROFILE_MARKETS, dt.date(2026, 1, 15))
    status = {(r["req_id"], r["system_code"]): r["status"] for r in rows}
    assert status[("EUAIA-26-OVERSIGHT", "CS-CREDIT")] == "upcoming"
    assert status[("EUAIA-4-LITERACY", None)] == "applies"
    assert status[("ZW-BREACH", None)] == "applies"      # no date recorded: treated as in force


def test_markets_without_a_pack_are_reported():
    packs = gaps.load_packs()
    assert gaps.uncovered_markets(packs, demo_systems(), PROFILE_MARKETS) == []
    without_uk = [p for p in packs if p["jurisdiction"] != "UK"]
    assert gaps.uncovered_markets(without_uk, demo_systems(), PROFILE_MARKETS) == ["UK"]
    # a voluntary standard covers no market's law
    voluntary = [p for p in packs if p["voluntary"]]
    assert {p["jurisdiction"] for p in voluntary} == {gaps.INTL}
    assert gaps.uncovered_markets(voluntary, demo_systems(), PROFILE_MARKETS) == ["EU", "UK", "ZA", "ZW"]


def test_uk_requirements_follow_where_systems_are_used():
    a = applies(gaps.applicability(requirements(), demo_systems(), PROFILE_MARKETS, AS_OF))
    assert ("UK-22-ADM", "CS-CREDIT") in a and ("UK-22-ADM", "FRAUD-TX") not in a
    assert ("UK-9-SPECIAL", "KYC-FACE") in a
    assert ("UK-13-14-NOTICE", "MKT-GEN") not in a             # used in the UK, but no personal data
    assert ("UK-13-14-NOTICE", "HR-CV") not in a               # personal data, but used only in Zimbabwe
    assert ("UK-FEE", None) in a and ("UK-37-DPO", None) in a  # KYC-FACE in the UK uses biometric data


def test_voluntary_standards_apply_in_every_market_and_rank_below_law():
    rows = gaps.applicability(requirements(), demo_systems(), PROFILE_MARKETS, AS_OF)
    a = applies(rows)
    # HR-CV is used only in Zimbabwe and MKT-GEN only in the UK and South Africa: a voluntary standard still covers them
    assert {("ISO42001-A5-IMPACT", c) for c in ("HR-CV", "MKT-GEN", "CS-CREDIT")} <= a
    assert ("ISO42001-5-POLICY", None) in a and ("NIST-GV-1.6-INVENTORY", None) in a
    assert ("ISO42001-A7-DATA", "FRAUD-TX") not in a           # a deployer of a vendor model does not prepare its data
    reason = next(r["reason"] for r in rows if (r["req_id"], r["system_code"]) == ("NIST-MG-2-OVERRIDE", "HR-CV"))
    assert "voluntary" in reason
    reqs = {r["req_id"]: r for r in requirements()}
    credit = demo_systems()[0]
    assert gaps.priority({"rating": "gap"}, reqs["UK-22-ADM"], credit)[1] > gaps.priority({"rating": "gap"}, reqs["NIST-MG-2-OVERRIDE"], credit)[1]


def test_passages_keep_document_text_word_for_word():
    text = (DEMO / "data-protection-policy.md").read_text(encoding="utf-8")
    passages = gaps.split_passages(7, "DP policy", text)
    assert all(p["ref"].startswith("D7.") for p in passages)
    assert all(p["text"] in text for p in passages)
    assert any("within 72 hours" in p["text"] and p["section"] == "7. Personal data breaches" for p in passages)
    assert max(len(p["text"]) for p in passages) <= gaps.PASSAGE_CHARS * 2


def test_batches_cover_every_applicable_item_once():
    systems = demo_systems()
    reqs = {r["req_id"]: r for r in requirements()}
    rows = [r for r in gaps.applicability(list(reqs.values()), systems, PROFILE_MARKETS, AS_OF) if r["status"] == "applies"]
    docs = [{"doc_id": i + 1, "title": d["title"], "system_id": None,
             "text": (DEMO / d["file"]).read_text(encoding="utf-8")} for i, d in enumerate(json.loads((DEMO / "documents.json").read_text()))]
    profile = {"name": "Contoso Pay (fictional)", "description": "A mobile wallet", "markets": PROFILE_MARKETS}
    batches = gaps.build_batches(rows, reqs, {s["code"]: s for s in systems}, docs, profile)
    covered = [(rid, b["system_code"]) for b in batches for rid in b["req_ids"]]
    assert sorted(covered, key=str) == sorted(((r["req_id"], r["system_code"]) for r in rows), key=str)
    assert all(len(b["req_ids"]) <= gaps.BATCH_SIZE for b in batches)
    credit = next(b for b in batches if b["system_code"] == "CS-CREDIT")
    assert credit["passages"][0]["ref"] == "INV-CS-CREDIT"
    assert "no human review" in credit["passages"][0]["text"]
    org = next(b for b in batches if b["system_code"] is None)
    assert org["subject"]["type"] == "organisation" and org["passages"][0]["ref"] == "INV-ALL"


def test_large_document_sets_send_matching_passages_only():
    filler = "\n\n".join(f"Paragraph {i} about canteen opening hours and parking." for i in range(1200))
    docs = [{"doc_id": 1, "title": "Big", "system_id": None, "text": filler + "\n\nBreaches are notified within 72 hours."}]
    passages = [p for d in docs for p in gaps.split_passages(d["doc_id"], d["title"], d["text"])]
    req = next(r for r in requirements() if r["req_id"] == "GDPR-33-34-BREACH")
    chosen = gaps.select_passages(passages, [req], None, set())
    assert any("72 hours" in p["text"] for p in chosen)
    assert sum(len(p["text"]) for p in chosen) <= gaps.PASSAGE_BUDGET


def test_priority_and_crosswalk():
    reqs = {r["req_id"]: r for r in requirements()}
    credit = demo_systems()[0]
    items = [
        {"req_id": "GDPR-33-34-BREACH", "subject_label": "Organisation", "rating": "met"},
        {"req_id": "ZW-BREACH", "subject_label": "Organisation", "rating": "gap"},
        {"req_id": "EUAIA-26-OVERSIGHT", "subject_label": "CS-CREDIT", "rating": "gap"},
        {"req_id": "GDPR-22-ADM", "subject_label": "CS-CREDIT", "rating": "partial"},
        {"req_id": "POPIA-71-ADM", "subject_label": "CS-CREDIT", "rating": "gap", "decision": "dismissed"},
    ]
    assert gaps.priority(items[2], reqs["EUAIA-26-OVERSIGHT"], credit)[0] == "high"
    assert gaps.priority(items[0], reqs["GDPR-33-34-BREACH"], None)[0] is None
    groups = {g["theme"]: g for g in gaps.crosswalk(items, reqs)}
    oversight = groups["human-oversight"]
    assert oversight["count"] == 2                      # the dismissed one is left out
    assert oversight["frameworks"] == ["EU AI Act", "GDPR"]
    breach = groups["breach-notification"]
    assert breach["count"] == 1
    assert "strictest, 24 hours" in breach["notes"][0]  # GDPR 72 h vs Zimbabwe 24 h


def test_word_documents_keep_headings_and_tables():
    import io

    import docx
    import pytest
    d = docx.Document()
    d.add_heading("AI Policy", level=1)
    d.add_paragraph("All staff complete AI training every year.")
    d.add_heading("Breaches", level=2)
    d.add_paragraph("Breaches are reported within 24 hours.")
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "Owner", "Chief Risk Officer"
    buf = io.BytesIO()
    d.save(buf)
    text = gaps.extract_text("policy.docx", buf.getvalue())
    assert "# AI Policy" in text and "## Breaches" in text and "Owner | Chief Risk Officer" in text
    passages = gaps.split_passages(3, "AI Policy", text)
    assert any(p["section"] == "Breaches" and "24 hours" in p["text"] for p in passages)
    with pytest.raises(ValueError):
        gaps.extract_text("notes.xlsx", b"not supported")


def test_an_approved_law_change_reopens_only_the_requirements_it_is_about():
    briefs = {b["change_id"]: b for b in json.loads((Path(__file__).parent / "fixtures" / "briefs.json").read_text(encoding="utf-8"))}
    reqs = requirements()
    hit = lambda cid: [m["req_id"] for m in gaps.affected_requirements(briefs[cid]["jurisdiction"], briefs[cid]["title"], briefs[cid]["brief"], reqs)]
    # EU chatbot transparency guidelines: telling people they are talking to AI (and telling people about high-risk AI).
    assert hit(2)[0] == "EUAIA-50-1-INTERACT" and set(hit(2)) <= {"EUAIA-50-1-INTERACT", "EUAIA-26-INFORM"}
    # EU breach guidance (72 -> 48 hours): GDPR breach notification only, not every requirement that mentions "inform".
    assert hit(3) == ["GDPR-33-34-BREACH"]
    # Zimbabwe licensing and transfers notice: the two Zimbabwe requirements it is about, nothing in other markets.
    assert set(hit(4)) == {"ZW-TRANSFER", "ZW-LICENCE"}
    match = gaps.affected_requirements("ZW", briefs[4]["title"], briefs[4]["brief"], reqs)
    assert "cross-border" in next(m for m in match if m["req_id"] == "ZW-TRANSFER")["words"]
