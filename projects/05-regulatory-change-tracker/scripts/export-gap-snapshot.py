"""Writes a finished gap assessment as one JSON snapshot, for showing it outside the console (for example on a website).

Run inside the console container, which has the database connection and the gap code:

    docker exec -i reg-console python - 11 < scripts/export-gap-snapshot.py > gap-snapshot.json

The argument is the assessment number. Only use it on demo data: the snapshot holds the findings, quotes and fixes, and the
company profile and AI inventory they are about. Document texts are not included, only their titles.
"""
from __future__ import annotations

import datetime as dt
import json
import sys

sys.path.insert(0, "/app")
import gaps          # noqa: E402
import gaps_db       # noqa: E402
from app import db   # noqa: E402

ITEM_FIELDS = ("req_id", "system_code", "jurisdiction", "rating", "priority", "finding", "evidence", "suggested_fix",
               "draft_wording", "effort", "verification", "reason")
REQ_FIELDS = ("req_id", "pack", "jurisdiction", "framework", "ref", "title", "requirement", "evidence", "scope", "theme",
              "severity", "parameters", "effective_from", "source_url", "pack_status")
SYSTEM_FIELDS = ("code", "name", "purpose", "role", "use_category", "markets", "affected_people", "personal_data",
                 "special_category_data", "automated_decisions", "interacts_with_people", "generates_content",
                 "human_oversight", "dpia_reference", "owner", "status")


def main(aid: int) -> dict:
    with db() as conn:
        a = gaps_db.assessment(conn, aid)
        if a is None or a["status"] != "done":
            raise SystemExit(f"assessment {aid} is not a finished assessment")
        items = gaps_db.items(conn, aid)
        reqs = {r["req_id"]: r for r in gaps_db.requirements(conn)}
        systems = {s["code"]: s for s in gaps_db.systems(conn)}
        prof = gaps_db.profile(conn)
        docs = gaps_db.documents(conn)
    snap = a["snapshot"] or {}
    packs = [p for p in gaps.load_packs() if p["id"] in snap.get("packs", [])]
    used = {i["req_id"] for i in items}
    in_packs = [r for r in reqs.values() if r["pack"] in {p["id"] for p in packs}]
    as_of = (a["started_at"] or a["created_at"]).date()
    live = [systems[c] for c in snap.get("systems", []) if c in systems]
    rows = gaps.applicability(in_packs, live, prof["markets"], as_of)

    def system(s: dict) -> dict:
        out = {k: s.get(k) for k in SYSTEM_FIELDS}
        label, ref, _ = gaps.USE_CATEGORIES.get(s["use_category"], gaps.USE_CATEGORIES["other"])
        out["use_label"], out["high_risk_ref"] = label, ref
        return out

    crosswalk = []
    for g in gaps.crosswalk(items, reqs):
        crosswalk.append({"theme": g["theme"], "label": g["label"], "deadlines": g["deadlines"], "notes": g["notes"],
                          "frameworks": g["frameworks"], "subjects": g["subjects"],
                          "items": [{"req_id": i["req_id"], "system_code": i["system_code"], "rating": i["rating"]} for i in g["items"]]})
    return {
        "about": "A governance gap assessment of a fictional company, exported from the Regulatory Change Tracker console. "
                 "Ratings and fixes come from the model; code decided what applies and checked every quote; nothing here is legal advice.",
        "exported_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "assessment": {"id": aid, "as_of": as_of.isoformat(), "finished_at": a.get("finished_at"), "provider": a["provider"],
                       "model": a["model"], "usage": a["usage"]},
        "company": {k: prof.get(k) for k in ("name", "sector", "markets", "description")},
        "systems": [system(s) for s in live],
        "documents": [{"title": d["title"], "doc_type": d["doc_type"], "system_code": d.get("system_code")}
                      for d in docs if d["doc_id"] in {x["doc_id"] for x in snap.get("documents", [])}],
        "packs": [{"id": p["id"], "title": p["title"], "jurisdiction": p["jurisdiction"], "framework": p["framework"],
                   "status": p.get("status"), "voluntary": p["voluntary"], "requirements": len(p["requirements"]),
                   "source_url": p.get("source_url")} for p in packs],
        "uncovered_markets": gaps.uncovered_markets(packs, live, prof["markets"]),
        "applicability": [r for r in rows if r["status"] != "applies" or r["req_id"] in used],
        "requirements": {k: {f: reqs[k].get(f) for f in REQ_FIELDS} for k in sorted(used)},
        "ratings": gaps.RATINGS,
        "themes": gaps.THEMES,
        "items": [{f: i.get(f) for f in ITEM_FIELDS} for i in items],
        "crosswalk": crosswalk,
    }


if __name__ == "__main__":
    json.dump(main(int(sys.argv[1])), sys.stdout, ensure_ascii=False, indent=1, default=str)
    sys.stdout.write("\n")
