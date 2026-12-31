import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import charts  # noqa: E402


def item(rating, pack="gdpr", jur="EU", system=None, priority=None, effort=None, theme="security", decision="open", **kw):
    return {"rating": rating, "pack": pack, "framework": "GDPR (Regulation (EU) 2016/679)", "ref": "Art. 32", "jurisdiction": jur,
            "system_code": system, "subject_label": system or "Contoso", "priority": priority, "effort": effort, "theme": theme,
            "decision": decision, **kw}


ITEMS = [
    item("met"), item("partial", priority="medium", effort="small"), item("gap", priority="high", effort="small"),
    item("gap", pack="eu-ai-act", system="CS-CREDIT", priority="high", effort="large", theme="transparency"),
    item("no_evidence", pack="zw-cdpa", jur="ZW", system="CS-CREDIT", priority="high", effort="medium"),
    item("gap", jur="UK", pack="uk-data-protection", priority="low", effort="small", decision="dismissed"),
]


def test_counts_and_shares():
    c = charts.counts(ITEMS)
    assert (c["met"], c["partial"], c["gap"], c["no_evidence"], c["total"]) == (1, 1, 3, 1, 6)
    assert c["open"] == 4                                   # the dismissed gap is not open
    assert c["pct_met"] == 17
    assert round(sum(s["pct"] for s in c["segments"])) == 100


def test_breakdowns_add_up_to_the_total():
    for rows in (charts.by_law(ITEMS), charts.by_system(ITEMS)):
        assert sum(r["total"] for r in rows) == 6
        assert sum(r["open"] for r in rows) == 4
    assert charts.by_system(ITEMS)[0]["label"] == "Organisation"      # organisation-wide first


def test_heatmap_marks_markets_a_system_is_not_used_in():
    h = charts.heat(ITEMS)
    assert h["cols"] == ["EU", "UK", "ZW"]
    rows = {r["subject"]: {c["market"]: c["n"] for c in r["cells"]} for r in h["rows"]}
    assert rows["CS-CREDIT"] == {"EU": 1, "UK": None, "ZW": 1}
    assert rows["Organisation"] == {"EU": 2, "UK": 0, "ZW": None}      # UK assessed, but its one gap was dismissed


def test_quick_wins_and_citation():
    pe = charts.priority_effort(ITEMS)
    assert pe["quick_wins"] == 1
    assert charts.citation(item("gap", pack="zw-cdpa", ref="CDPA s. 14")) == "Zimbabwe CDPA"
    assert charts.citation(item("gap", pack="uk-data-protection", ref="UK GDPR Art. 30")) == "UK GDPR / DPA 2018 Art. 30"
    assert charts.citation(item("gap")) == "GDPR Art. 32"


def test_empty_assessment():
    s = charts.summary([])
    assert s["counts"]["total"] == 0 and s["counts"]["pct_met"] == 0 and s["heat"]["rows"] == []


def test_workbook_is_a_coloured_xlsx():
    import openpyxl
    import xlsx_export
    data = xlsx_export.workbook({"assessment_id": 1, "as_of": "2026-12-30", "model": "m", "provider": "p", "snapshot": {}},
                                [dict(i, title="T", evidence=[{"quote": "q", "title": "Doc"}]) for i in ITEMS],
                                {"name": "Contoso"}, [], {"met": "Met", "partial": "Partly met", "gap": "Gap", "no_evidence": "No evidence"}, {})
    assert data[:2] == b"PK"
    wb = openpyxl.load_workbook(io.BytesIO(data))
    assert wb.sheetnames == ["Summary", "Gap register", "All checks", "Scope"]
    assert wb["Summary"].cell(4, 2).fill.start_color.rgb.endswith("0D9488")
    assert wb["Gap register"].max_row == 1 + 5
