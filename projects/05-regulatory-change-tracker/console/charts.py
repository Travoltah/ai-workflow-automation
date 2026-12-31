"""Numbers behind the console's charts: pure functions over assessment items, so they are easy to test.

Colours are the palette validated for the portfolio page (colour-blind-safe adjacent pairs; amber is below 3:1 on white, so
every chart also has a legend, labels and a table view). The templates draw the charts in HTML and CSS, without a library.
"""
from __future__ import annotations

from gaps import OPEN_RATINGS, RATINGS, THEMES

RATING_KEYS = ["met", "partial", "gap", "no_evidence"]
RATING_FILL = {"met": "#0d9488", "partial": "#f2a600", "gap": "#dc3c3d", "no_evidence": "#64748b"}
RATING_INK = {"met": "#ffffff", "partial": "#0b0b0b", "gap": "#ffffff", "no_evidence": "#ffffff"}
RATING_TINT = {"met": "#ccfbf1", "partial": "#fef3c7", "gap": "#fee2e2", "no_evidence": "#e2e8f0"}
RATING_TEXT = {"met": "#115e59", "partial": "#92400e", "gap": "#991b1b", "no_evidence": "#334155"}
PRIORITY_COLOURS = {"high": ("#dc2626", "#ffffff"), "medium": ("#fef3c7", "#78350f"), "low": ("#f1f5f9", "#475569")}
BLUE_RAMP = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
PRIORITIES = ["high", "medium", "low"]
EFFORTS = ["small", "medium", "large"]
MARKET_ORDER = ["EU", "UK"]

SHORT = {"eu-ai-act": "EU AI Act", "gdpr": "GDPR", "uk-data-protection": "UK GDPR / DPA 2018", "za-popia": "POPIA",
         "zw-cdpa": "Zimbabwe CDPA", "iso-42001": "ISO/IEC 42001", "nist-ai-rmf": "NIST AI RMF"}


def law_name(item: dict) -> str:
    if item.get("pack") in SHORT:
        return SHORT[item["pack"]]
    name = (item.get("framework") or "").split(" (")[0].split(" [")[0]
    return name or item.get("pack") or "Other"


def citation(item: dict) -> str:
    """"EU AI Act Art. 27"; Zimbabwe refs repeat the Act's name, so those show the name, or the name and the instrument."""
    name, ref = law_name(item), item.get("ref") or ""
    if not ref or ref.startswith("CDPA"):
        return name
    return f"{name}, {ref}" if item.get("pack") == "zw-cdpa" else f"{name} {ref.replace('UK GDPR ', '')}"


def is_open(item: dict) -> bool:
    return item.get("rating") in OPEN_RATINGS and item.get("decision") != "dismissed"


def counts(items: list[dict]) -> dict:
    c = {k: 0 for k in RATING_KEYS}
    for i in items:
        if i.get("rating") in c:
            c[i["rating"]] += 1
    c["total"] = sum(c[k] for k in RATING_KEYS)
    c["open"] = sum(1 for i in items if is_open(i))
    c["pct_met"] = round(100 * c["met"] / c["total"]) if c["total"] else 0
    c["segments"] = [{"key": k, "label": RATINGS[k], "n": c[k], "pct": (100 * c[k] / c["total"]) if c["total"] else 0,
                      "fill": RATING_FILL[k], "ink": RATING_INK[k]} for k in RATING_KEYS]
    return c


def _group(items: list[dict], key) -> list[dict]:
    groups: dict[str, list[dict]] = {}
    for i in items:
        if i.get("rating") in RATING_FILL:
            groups.setdefault(key(i), []).append(i)
    return [{"label": label, **counts(rows)} for label, rows in groups.items()]


def by_law(items: list[dict]) -> list[dict]:
    rows = _group(items, law_name)
    return sorted(rows, key=lambda r: (-r["open"], r["label"]))


def subject(item: dict) -> str:
    return item.get("system_code") or "Organisation"


def by_system(items: list[dict]) -> list[dict]:
    rows = _group(items, subject)
    names = {subject(i): i.get("subject_label") or subject(i) for i in items}
    for r in rows:
        r["name"] = names.get(r["label"], r["label"])
    return sorted(rows, key=lambda r: (r["label"] != "Organisation", -r["open"], r["label"]))


def markets(items: list[dict]) -> list[str]:
    found = {i.get("jurisdiction") for i in items if i.get("jurisdiction")}
    return [m for m in MARKET_ORDER if m in found] + sorted(found - set(MARKET_ORDER) - {"INTL"}) + (["INTL"] if "INTL" in found else [])


def heat(items: list[dict]) -> dict:
    """Open gaps per subject and market. None where nothing was assessed (the system is not used there)."""
    cols = markets(items)
    subjects = [r["label"] for r in by_system(items)]
    assessed = {(subject(i), i.get("jurisdiction")) for i in items if i.get("rating")}
    grid = {(s, m): 0 for (s, m) in assessed}
    for i in items:
        if is_open(i):
            grid[(subject(i), i.get("jurisdiction"))] = grid.get((subject(i), i.get("jurisdiction")), 0) + 1
    top = max(grid.values(), default=0)
    rows = []
    for s in subjects:
        cells = []
        for m in cols:
            n = grid.get((s, m))
            if n is None:
                cells.append({"market": m, "n": None})
                continue
            step = 0 if n == 0 or top == 0 else min(len(BLUE_RAMP) - 1, round((n / top) * (len(BLUE_RAMP) - 1)))
            fill = "#f8fafc" if n == 0 else BLUE_RAMP[step]
            cells.append({"market": m, "n": n, "fill": fill, "ink": "#ffffff" if step >= 3 else "#0f172a"})
        rows.append({"subject": s, "cells": cells, "total": sum(c["n"] or 0 for c in cells)})
    return {"cols": cols, "rows": rows, "max": top, "legend": BLUE_RAMP}


def priority_effort(items: list[dict]) -> dict:
    grid = {(p, e): 0 for p in PRIORITIES for e in EFFORTS}
    for i in items:
        if is_open(i) and i.get("priority") in PRIORITIES and i.get("effort") in EFFORTS:
            grid[(i["priority"], i["effort"])] += 1
    top = max(grid.values(), default=0)
    return {"rows": [{"priority": p, "cells": [{"effort": e, "n": grid[(p, e)],
                                                "size": (grid[(p, e)] / top) if top else 0} for e in EFFORTS]} for p in PRIORITIES],
            "quick_wins": grid[("high", "small")], "efforts": EFFORTS}


def by_theme(items: list[dict]) -> list[dict]:
    groups: dict[str, int] = {}
    for i in items:
        if is_open(i):
            groups[i.get("theme") or "other"] = groups.get(i.get("theme") or "other", 0) + 1
    top = max(groups.values(), default=0)
    rows = [{"theme": t, "label": THEMES.get(t, t), "n": n, "pct": (100 * n / top) if top else 0} for t, n in groups.items()]
    return sorted(rows, key=lambda r: (-r["n"], r["label"]))


def priorities(items: list[dict]) -> dict:
    out = {p: 0 for p in PRIORITIES}
    for i in items:
        if is_open(i) and i.get("priority") in out:
            out[i["priority"]] += 1
    return out


def summary(items: list[dict]) -> dict:
    """Everything the assessment overview draws."""
    return {"counts": counts(items), "by_law": by_law(items), "by_system": by_system(items), "heat": heat(items),
            "priority_effort": priority_effort(items), "by_theme": by_theme(items), "priorities": priorities(items),
            "top": [i for i in items if is_open(i) and i.get("priority") == "high"][:5],
            "laws": sorted({law_name(i) for i in items}), "subjects": [r["label"] for r in by_system(items)]}


PALETTE = {"fill": RATING_FILL, "ink": RATING_INK, "tint": RATING_TINT, "text": RATING_TEXT, "priority": PRIORITY_COLOURS,
           "keys": RATING_KEYS, "labels": RATINGS}
