"""The gap assessment as an Excel workbook, in the console's colours: a summary with coloured totals and tables, the gap register,
every check, and what was covered."""
from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

import charts

NAVY, LINE = "0B1324", "E3E8EF"
THIN = Side(style="thin", color=LINE)
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical="top")
COLUMNS = [("Priority", 10), ("Rating", 13), ("Review", 11), ("Requirement", 34), ("Law", 24), ("Market", 9), ("Subject", 14),
           ("Finding", 60), ("Evidence", 60), ("Suggested fix", 60), ("Effort", 9), ("Owner", 18), ("Jira", 10), ("Note", 30)]


def _hex(c: str) -> str:
    return c.lstrip("#").upper()


def _fill(c: str) -> PatternFill:
    return PatternFill("solid", start_color=_hex(c), end_color=_hex(c))


def _header(ws, row: int, labels: list[str], fills: list[str | None] | None = None) -> None:
    for col, label in enumerate(labels, 1):
        cell = ws.cell(row=row, column=col, value=label)
        f = (fills or [None] * len(labels))[col - 1]
        cell.fill = _fill(f or NAVY)
        cell.font = Font(bold=True, color="0B0B0B" if f == charts.RATING_FILL["partial"] else "FFFFFF")
        cell.alignment = Alignment(horizontal="center" if col > 1 else "left", vertical="center", wrap_text=True)
        cell.border = BOX


def _result_table(ws, row: int, title: str, rows: list[dict], total: dict) -> int:
    ws.cell(row=row, column=1, value=title).font = Font(bold=True, size=13, color=NAVY)
    row += 1
    keys = charts.RATING_KEYS
    _header(ws, row, [title.split(" by ")[-1].capitalize()] + [charts.PALETTE["labels"][k] for k in keys] + ["Open", "Total"],
            [None] + [charts.RATING_FILL[k] for k in keys] + [None, None])
    for r in rows + [{**total, "label": "All"}]:
        row += 1
        ws.cell(row=row, column=1, value=r["label"]).font = Font(bold=r["label"] == "All")
        for j, k in enumerate(keys, 2):
            cell = ws.cell(row=row, column=j, value=r[k])
            if r[k]:
                cell.fill = _fill(charts.RATING_TINT[k])
                cell.font = Font(bold=True, color=_hex(charts.RATING_TEXT[k]))
            cell.alignment = Alignment(horizontal="center")
        ws.cell(row=row, column=6, value=r["open"]).font = Font(bold=True)
        ws.cell(row=row, column=7, value=r["total"]).font = Font(bold=r["label"] == "All")
        for col in range(1, 8):
            ws.cell(row=row, column=col).border = BOX
            if r["label"] == "All" and col in (1, 6, 7):
                ws.cell(row=row, column=col).fill = _fill("#F1F5F9")
    return row + 2


def _register(ws, items: list[dict], labels: dict) -> None:
    _header(ws, 1, [c for c, _ in COLUMNS])
    for col, (_, width) in enumerate(COLUMNS, 1):
        ws.column_dimensions[get_column_letter(col)].width = width
    for n, i in enumerate(items, 2):
        values = [(i.get("priority") or "").upper(), labels.get(i.get("rating"), i.get("rating") or "not assessed"), i.get("decision"),
                  i.get("title"), charts.citation(i), i.get("jurisdiction"), i.get("system_code") or "Organisation", i.get("finding"),
                  "\n".join(f"“{e['quote']}” ({e['title']})" for e in i.get("evidence") or []),
                  i.get("fix_edited") or i.get("suggested_fix"), i.get("effort"), i.get("owner"), i.get("jira_key"), i.get("review_note")]
        for col, v in enumerate(values, 1):
            cell = ws.cell(row=n, column=col, value=v)
            cell.alignment = WRAP
            cell.border = BOX
        rating = i.get("rating")
        if rating in charts.RATING_FILL:
            rc = ws.cell(row=n, column=2)
            rc.fill = _fill(charts.RATING_FILL[rating])
            rc.font = Font(bold=True, color=_hex(charts.RATING_INK[rating]))
            ws.cell(row=n, column=1).border = Border(left=Side(style="thick", color=_hex(charts.RATING_FILL[rating])), top=THIN, bottom=THIN, right=THIN)
        if i.get("priority") in charts.PRIORITY_COLOURS:
            fill, ink = charts.PRIORITY_COLOURS[i["priority"]]
            pc = ws.cell(row=n, column=1)
            pc.fill = _fill(fill)
            pc.font = Font(bold=True, color=_hex(ink))
            pc.alignment = Alignment(horizontal="center", vertical="top")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}{max(1, len(items) + 1)}"


def workbook(a: dict, items: list[dict], profile: dict, themes: list[dict], labels: dict, packs: dict) -> bytes:
    s = charts.summary(items)
    c = s["counts"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.sheet_view.showGridLines = False
    for col, width in zip("ABCDEFG", (30, 13, 13, 13, 13, 11, 11)):
        ws.column_dimensions[col].width = width
    ws["A1"] = f"Governance gap assessment #{a['assessment_id']}: {profile.get('name', '')}"
    ws["A1"].font = Font(bold=True, size=16, color=NAVY)
    ws["A2"] = f"As of {a['as_of']} · rated by {a.get('model') or ''} · a gap analysis for people to review, not legal advice"
    ws["A2"].font = Font(italic=True, color="5B6678")

    # Coloured totals, one tile per rating, with its share.
    for j, k in enumerate(charts.RATING_KEYS, 2):
        for r, v in ((4, labels[k]), (5, c[k]), (6, f"{round(100 * c[k] / c['total']) if c['total'] else 0}%")):
            cell = ws.cell(row=r, column=j, value=v)
            cell.fill = _fill(charts.RATING_FILL[k] if r == 4 else charts.RATING_TINT[k])
            cell.font = Font(bold=True, size=18 if r == 5 else 11,
                             color=_hex(charts.RATING_INK[k] if r == 4 else charts.RATING_TEXT[k]))
            cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.cell(row=4, column=1, value="Checks").font = Font(bold=True)
    ws.cell(row=5, column=1, value=f"{c['total']} checks · {c['pct_met']}% fully met").font = Font(bold=True, size=12)
    ws.cell(row=6, column=1, value=f"{c['open']} open gaps · {s['priorities']['high']} high priority").font = Font(color="991B1B", bold=True)
    ws.row_dimensions[5].height = 30

    row = _result_table(ws, 8, "Results by law", s["by_law"], c)
    row = _result_table(ws, row, "Results by AI system", s["by_system"], c)
    ws.cell(row=row, column=1, value="Open gaps by theme").font = Font(bold=True, size=13, color=NAVY)
    _header(ws, row + 1, ["Theme", "Open gaps"])
    for n, t in enumerate(s["by_theme"], row + 2):
        ws.cell(row=n, column=1, value=t["label"]).border = BOX
        cell = ws.cell(row=n, column=2, value=t["n"])
        cell.border, cell.alignment, cell.font = BOX, Alignment(horizontal="center"), Font(bold=True)
        step = min(len(charts.BLUE_RAMP) - 1, round((t["pct"] / 100) * (len(charts.BLUE_RAMP) - 1)))
        cell.fill = _fill(charts.BLUE_RAMP[step])
        if step >= 3:
            cell.font = Font(bold=True, color="FFFFFF")

    reg = wb.create_sheet("Gap register")
    _register(reg, [i for i in items if i.get("rating") in ("gap", "no_evidence", "partial")], labels)
    every = wb.create_sheet("All checks")
    _register(every, items, labels)

    scope = wb.create_sheet("Scope")
    scope.column_dimensions["A"].width = 26
    scope.column_dimensions["B"].width = 90
    snap = a.get("snapshot") or {}
    rows = [("Organisation", profile.get("name")), ("Assessment", f"#{a['assessment_id']}"), ("As of", str(a["as_of"])),
            ("Model", f"{a.get('model')} ({a.get('provider')})"),
            ("Requirement packs", ", ".join(packs[p]["title"] if p in packs else p for p in snap.get("packs", []))),
            ("Not assessed (no pack)", ", ".join(snap.get("uncovered_markets", [])) or "none"),
            ("Documents", "\n".join(d.get("title", "") for d in snap.get("documents", []))),
            ("Note", "A gap analysis for people to review, not legal advice. Requirements are summaries in our own words; check them "
                     "against the official text.")]
    for n, (k, v) in enumerate(rows, 1):
        scope.cell(row=n, column=1, value=k).font = Font(bold=True)
        scope.cell(row=n, column=2, value=v).alignment = WRAP
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
