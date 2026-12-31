"""Database reads and writes for the gap assessment (phase 4). The rules themselves are in gaps.py.
Every change is recorded in reg.config_changes, like the rest of the console."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from psycopg.types.json import Jsonb

import gaps
import store

DEMO = Path(__file__).parent / "demo" / "gaps"
SYSTEM_FIELDS = ("code", "name", "purpose", "role", "use_category", "markets", "affected_people", *gaps.FLAGS,
                 "human_oversight", "dpia_reference", "owner", "status", "notes")


# ── packs ───────────────────────────────────────────────────────────────────
def import_pack(conn, pack: dict, who: str) -> int:
    rows = gaps.pack_rows(pack)
    with conn.transaction():
        for r in rows:
            conn.execute(
                """INSERT INTO reg.requirements (req_id, pack, jurisdiction, framework, ref, title, requirement, evidence, scope,
                       applies_if, effective_from, theme, severity, parameters, keywords, source_url, pack_status, imported_at)
                   VALUES (%(req_id)s, %(pack)s, %(jurisdiction)s, %(framework)s, %(ref)s, %(title)s, %(requirement)s, %(evidence)s,
                       %(scope)s, %(applies_if)s, %(effective_from)s, %(theme)s, %(severity)s, %(parameters)s, %(keywords)s,
                       %(source_url)s, %(pack_status)s, now())
                   ON CONFLICT (req_id) DO UPDATE SET pack = EXCLUDED.pack, jurisdiction = EXCLUDED.jurisdiction,
                       framework = EXCLUDED.framework, ref = EXCLUDED.ref, title = EXCLUDED.title, requirement = EXCLUDED.requirement,
                       evidence = EXCLUDED.evidence, scope = EXCLUDED.scope, applies_if = EXCLUDED.applies_if,
                       effective_from = EXCLUDED.effective_from, theme = EXCLUDED.theme, severity = EXCLUDED.severity,
                       parameters = EXCLUDED.parameters, keywords = EXCLUDED.keywords, source_url = EXCLUDED.source_url,
                       pack_status = EXCLUDED.pack_status, imported_at = now()""",
                {**r, "applies_if": Jsonb(r["applies_if"]), "parameters": Jsonb(r["parameters"])})
        store.log(conn, who, "gap assessment", f"imported requirement pack {pack['id']}", {"requirements": len(rows)})
    return len(rows)


def remove_pack(conn, pack_id: str, who: str) -> int:
    n = conn.execute("DELETE FROM reg.requirements WHERE pack = %s", (pack_id,)).rowcount
    store.log(conn, who, "gap assessment", f"removed requirement pack {pack_id}", {"requirements": n})
    return n


def imported_packs(conn) -> dict[str, dict]:
    rows = conn.execute("""SELECT pack, count(*) AS n, max(imported_at) AS imported_at FROM reg.requirements GROUP BY pack""").fetchall()
    return {r["pack"]: r for r in rows}


def requirements(conn) -> list[dict]:
    return conn.execute("SELECT * FROM reg.requirements ORDER BY jurisdiction, pack, req_id").fetchall()


# ── the AI inventory ────────────────────────────────────────────────────────
def systems(conn) -> list[dict]:
    return conn.execute("SELECT * FROM reg.ai_systems ORDER BY code").fetchall()


def known_markets(conn) -> set[str]:
    return {r["code"] for r in conn.execute("SELECT code FROM reg.jurisdictions").fetchall()}


def save_systems(conn, rows: list[dict], who: str, is_demo: bool = False) -> tuple[int, int]:
    """Adds or updates systems by code. Returns (added, updated)."""
    added = updated = 0
    with conn.transaction():
        for s in rows:
            existing = conn.execute("SELECT system_id FROM reg.ai_systems WHERE upper(code) = upper(%s)", (s["code"],)).fetchone()
            values = {f: s.get(f, "" if f not in gaps.FLAGS else False) for f in SYSTEM_FIELDS}
            values["is_demo"] = is_demo
            if existing:
                sets = ", ".join(f"{f} = %({f})s" for f in values if f != "code")
                conn.execute(f"UPDATE reg.ai_systems SET {sets}, updated_at = now() WHERE system_id = %(id)s", {**values, "id": existing["system_id"]})
                updated += 1
            else:
                cols = ", ".join(values)
                conn.execute(f"INSERT INTO reg.ai_systems ({cols}) VALUES ({', '.join(f'%({c})s' for c in values)})", values)
                added += 1
        store.log(conn, who, "gap assessment", "imported the AI inventory", {"added": added, "updated": updated})
    return added, updated


def delete_system(conn, code: str, who: str) -> bool:
    n = conn.execute("DELETE FROM reg.ai_systems WHERE code = %s", (code,)).rowcount
    if n:
        store.log(conn, who, "gap assessment", f"deleted AI system {code}")
    return bool(n)


# ── documents ───────────────────────────────────────────────────────────────
def documents(conn, with_text: bool = False) -> list[dict]:
    cols = "d.*" if with_text else "d.doc_id, d.title, d.doc_type, d.filename, d.system_id, d.sha256, d.uploaded_by, d.uploaded_at, d.is_demo, length(d.text) AS chars"
    return conn.execute(f"""SELECT {cols}, s.code AS system_code FROM reg.gov_documents d
                            LEFT JOIN reg.ai_systems s USING (system_id) ORDER BY d.doc_id""").fetchall()


def document(conn, doc_id: int) -> dict | None:
    return conn.execute("""SELECT d.*, s.code AS system_code FROM reg.gov_documents d LEFT JOIN reg.ai_systems s USING (system_id)
                           WHERE doc_id = %s""", (doc_id,)).fetchone()


def add_document(conn, title: str, doc_type: str, filename: str, text: str, system_code: str | None, who: str,
                 is_demo: bool = False) -> int:
    system_id = None
    if system_code:
        row = conn.execute("SELECT system_id FROM reg.ai_systems WHERE code = %s", (system_code,)).fetchone()
        system_id = row["system_id"] if row else None
    doc_id = conn.execute(
        """INSERT INTO reg.gov_documents (title, doc_type, filename, system_id, text, sha256, uploaded_by, is_demo)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING doc_id""",
        (title, doc_type, filename, system_id, text, gaps.sha256(text), who, is_demo)).fetchone()["doc_id"]
    store.log(conn, who, "gap assessment", f"uploaded document {title}", {"doc_id": doc_id, "chars": len(text)})
    return doc_id


def delete_document(conn, doc_id: int, who: str) -> bool:
    row = conn.execute("DELETE FROM reg.gov_documents WHERE doc_id = %s RETURNING title", (doc_id,)).fetchone()
    if row:
        store.log(conn, who, "gap assessment", f"deleted document {row['title']}", {"doc_id": doc_id})
    return bool(row)


# ── the demo set (fictional Contoso Pay) ────────────────────────────────────
def load_demo(conn, who: str) -> dict:
    """Loads the fictional inventory and documents with planted gaps, and imports every law pack (not the voluntary standards)."""
    rows, errors = gaps.parse_inventory((DEMO / "inventory.csv").read_text(encoding="utf-8"), known_markets(conn))
    if errors:
        raise ValueError("; ".join(errors))
    remove_demo(conn, who, log=False)
    save_systems(conn, rows, who, is_demo=True)
    docs = 0
    for d in json.loads((DEMO / "documents.json").read_text(encoding="utf-8")):
        if not conn.execute("SELECT 1 FROM reg.gov_documents WHERE title = %s", (d["title"],)).fetchone():
            add_document(conn, d["title"], d["doc_type"], d["file"], (DEMO / d["file"]).read_text(encoding="utf-8"),
                         d.get("system_code"), who, is_demo=True)
            docs += 1
    packs = 0
    for p in gaps.load_packs():
        if p["voluntary"]:                               # ISO 42001 and NIST AI RMF are opt-in, not part of the demo
            continue
        import_pack(conn, p, who)
        packs += 1
    return {"systems": len(rows), "documents": docs, "packs": packs}


def remove_demo(conn, who: str, log: bool = True) -> None:
    conn.execute("DELETE FROM reg.gov_documents WHERE is_demo")
    conn.execute("DELETE FROM reg.ai_systems WHERE is_demo")
    if log:
        store.log(conn, who, "gap assessment", "removed the demo inventory and documents")


# ── applicability and assessments ───────────────────────────────────────────
def profile(conn) -> dict:
    return conn.execute("SELECT * FROM reg.company_profile WHERE id = 1").fetchone()


def applicability(conn, as_of: dt.date | None = None) -> dict:
    """Everything the applicability page and a new assessment need."""
    reqs = requirements(conn)
    syss = systems(conn)
    prof = profile(conn)
    as_of = as_of or dt.date.today()
    rows = gaps.applicability(reqs, syss, prof["markets"], as_of)
    packs = gaps.load_packs()
    imported = imported_packs(conn)
    return {"rows": rows, "requirements": {r["req_id"]: r for r in reqs}, "systems": {s["code"]: s for s in syss},
            "profile": prof, "as_of": as_of,
            "uncovered": gaps.uncovered_markets([p for p in packs if p["id"] in imported], syss, prof["markets"])}


def subject_label(system: dict | None) -> str:
    return "Organisation" if system is None else f"{system['code']} · {system['name']}"


def create_assessment(conn, selected: set[tuple[str, str | None]], who: str) -> int:
    """Creates an assessment for the selected (req_id, system_code) pairs that apply, with its batches and items."""
    ctx = applicability(conn)
    chosen = [r for r in ctx["rows"] if r["status"] == "applies" and (r["req_id"], r["system_code"]) in selected]
    if not chosen:
        raise ValueError("Select at least one requirement that applies.")
    docs = documents(conn, with_text=True)
    batches = gaps.build_batches(chosen, ctx["requirements"], ctx["systems"], docs, ctx["profile"])
    excluded = [[r["req_id"], r["system_code"]] for r in ctx["rows"]
                if r["status"] == "applies" and (r["req_id"], r["system_code"]) not in selected]
    snapshot = {"systems": sorted(ctx["systems"]), "documents": [{"doc_id": d["doc_id"], "title": d["title"], "sha256": d["sha256"]} for d in docs],
                "packs": sorted(imported_packs(conn)), "uncovered_markets": ctx["uncovered"],
                "excluded": len(excluded), "excluded_pairs": excluded}
    with conn.transaction():
        aid = conn.execute("INSERT INTO reg.assessments (started_by, as_of, snapshot) VALUES (%s, %s, %s) RETURNING assessment_id",
                           (who, ctx["as_of"], Jsonb(snapshot))).fetchone()["assessment_id"]
        for b in batches:
            system = ctx["systems"].get(b["system_code"]) if b["system_code"] else None
            bid = conn.execute(
                """INSERT INTO reg.assessment_batches (assessment_id, system_id, subject, req_ids, passages)
                   VALUES (%s, %s, %s, %s, %s) RETURNING batch_id""",
                (aid, system["system_id"] if system else None, Jsonb(b["subject"]), b["req_ids"], Jsonb(b["passages"]))).fetchone()["batch_id"]
            for it in b["items"]:
                conn.execute(
                    """INSERT INTO reg.assessment_items (assessment_id, batch_id, req_id, system_id, subject_label, reason, owner)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                    (aid, bid, it["req_id"], system["system_id"] if system else None, subject_label(system), it["reason"],
                     (system or {}).get("owner") or None))
        store.log(conn, who, "gap assessment", f"created assessment #{aid}",
                  {"items": len(chosen), "calls": len(batches), "excluded": snapshot["excluded"]})
    return aid


def start(conn, assessment_id: int) -> bool:
    s = store.get_settings(conn)
    return conn.execute("SELECT reg.start_assessment(%s, %s, %s) AS ok",
                        (assessment_id, s["llm_provider"], s["analysis_model"])).fetchone()["ok"]


def fail(conn, assessment_id: int, error: str) -> None:
    conn.execute("UPDATE reg.assessments SET status = 'failed', error = %s, finished_at = now() WHERE assessment_id = %s AND status = 'running'",
                 (error[:2000], assessment_id))


def retry_errors(conn, assessment_id: int, who: str) -> int:
    """Sends the batches that failed back to the model; everything already assessed is kept."""
    with conn.transaction():
        n = conn.execute("UPDATE reg.assessment_batches SET status = 'pending', error = NULL WHERE assessment_id = %s AND status = 'error'",
                         (assessment_id,)).rowcount
        conn.execute("""UPDATE reg.assessment_items SET status = 'pending', verification = '{}'
                        WHERE assessment_id = %s AND status = 'error'""", (assessment_id,))
        conn.execute("""UPDATE reg.assessment_batches b SET status = 'pending' WHERE assessment_id = %s
                        AND EXISTS (SELECT 1 FROM reg.assessment_items i WHERE i.batch_id = b.batch_id AND i.status = 'pending')""",
                     (assessment_id,))
        conn.execute("UPDATE reg.assessments SET status = 'ready', error = NULL WHERE assessment_id = %s", (assessment_id,))
        store.log(conn, who, "gap assessment", f"retried failed calls in assessment #{assessment_id}", {"batches": n})
    return n


def assessments(conn) -> list[dict]:
    return conn.execute("""SELECT a.*, (SELECT count(*) FROM reg.assessment_items i WHERE i.assessment_id = a.assessment_id) AS items,
                              (SELECT count(*) FROM reg.assessment_items i WHERE i.assessment_id = a.assessment_id
                                  AND i.rating IN ('gap', 'no_evidence', 'partial') AND i.decision <> 'dismissed') AS open_gaps,
                              (SELECT jsonb_object_agg(rating, n) FROM (SELECT rating, count(*) AS n FROM reg.assessment_items i
                                  WHERE i.assessment_id = a.assessment_id AND rating IS NOT NULL GROUP BY rating) x) AS ratings
                           FROM reg.assessments a ORDER BY assessment_id DESC LIMIT 50""").fetchall()


def assessment(conn, assessment_id: int) -> dict | None:
    a = conn.execute("SELECT * FROM reg.assessments WHERE assessment_id = %s", (assessment_id,)).fetchone()
    if a:
        a["progress"] = conn.execute("""SELECT count(*) AS calls, count(*) FILTER (WHERE status = 'done') AS done,
                                           count(*) FILTER (WHERE status = 'error') AS errors
                                        FROM reg.assessment_batches WHERE assessment_id = %s""", (assessment_id,)).fetchone()
    return a


def items(conn, assessment_id: int) -> list[dict]:
    """Items with their requirement and system, ranked: open gaps by priority first."""
    rows = conn.execute("""SELECT i.*, r.title, r.framework, r.ref, r.pack, r.jurisdiction, r.theme, r.severity, r.requirement, r.pack_status,
                                  s.code AS system_code
                           FROM reg.assessment_items i JOIN reg.requirements r USING (req_id)
                           LEFT JOIN reg.ai_systems s ON s.system_id = i.system_id
                           WHERE i.assessment_id = %s""", (assessment_id,)).fetchall()
    by_id = {s["system_id"]: s for s in systems(conn)}
    for it in rows:
        it["priority"], it["score"] = gaps.priority(it, it, by_id.get(it["system_id"]))
    order = {"gap": 0, "no_evidence": 1, "partial": 2, "met": 3, None: 4}
    rows.sort(key=lambda it: (it["decision"] == "dismissed", -it["score"], order[it["rating"]], it["subject_label"], it["req_id"]))
    return rows


def decide(conn, item_id: int, decision: str, fix: str, note: str, who: str, owner: str = "") -> bool:
    if decision not in ("accepted", "dismissed", "open"):
        return False
    row = conn.execute("""UPDATE reg.assessment_items SET decision = %s, fix_edited = NULLIF(%s, ''), review_note = NULLIF(%s, ''),
                              owner = COALESCE(NULLIF(%s, ''), owner), reviewer = %s, decided_at = now()
                          WHERE item_id = %s AND status <> 'pending' RETURNING assessment_id, req_id, subject_label""",
                       (decision, fix.strip(), note.strip(), " ".join(owner.split()), who, item_id)).fetchone()
    if row:
        store.log(conn, who, "gap assessment", f"{decision} {row['req_id']} for {row['subject_label']}",
                  {"assessment_id": row["assessment_id"], "item_id": item_id})
    return bool(row)


# ── Jira tasks for accepted gaps ────────────────────────────────────────────
def tasks_outstanding(conn, assessment_id: int) -> dict:
    return conn.execute("""SELECT count(*) FILTER (WHERE jira_key IS NULL AND task_state IS DISTINCT FROM 'creating') AS missing,
                                  count(*) FILTER (WHERE task_state = 'failed') AS failed,
                                  count(*) FILTER (WHERE jira_key IS NOT NULL) AS created
                           FROM reg.assessment_items WHERE assessment_id = %s AND decision = 'accepted'""", (assessment_id,)).fetchone()


# ── staying current ─────────────────────────────────────────────────────────
def latest_in_chain(conn, assessment_id: int) -> bool:
    """True when no later update has been made from this assessment."""
    return conn.execute("SELECT NOT EXISTS (SELECT 1 FROM reg.assessments WHERE based_on = %s) AS yes", (assessment_id,)).fetchone()["yes"]


def law_changes_since(conn, a: dict) -> list[dict]:
    """Regulatory changes approved in the tracker after this assessment started, with the requirements in it each one is about."""
    since = a["started_at"] or a["created_at"]
    changes = conn.execute("""SELECT c.change_id, c.brief, c.reviewed_at, c.reviewed_by, d.title, d.url, s.jurisdiction
                              FROM reg.changes c JOIN reg.documents d USING (doc_id) JOIN reg.sources s USING (source_id)
                              WHERE c.status = 'approved' AND c.reviewed_at > %s ORDER BY c.reviewed_at""", (since,)).fetchall()
    if not changes:
        return []
    in_assessment = conn.execute("""SELECT i.req_id, r.title, r.jurisdiction, r.keywords, array_agg(DISTINCT i.subject_label) AS subjects
                                    FROM reg.assessment_items i JOIN reg.requirements r USING (req_id)
                                    WHERE i.assessment_id = %s GROUP BY i.req_id, r.title, r.jurisdiction, r.keywords""",
                                 (a["assessment_id"],)).fetchall()
    by_id = {r["req_id"]: r for r in in_assessment}
    out = []
    for c in changes:
        matches = gaps.affected_requirements(c["jurisdiction"], c["title"], c["brief"] or {}, in_assessment)
        out.append({**c, "matches": [{**m, "title": by_id[m["req_id"]]["title"], "subjects": by_id[m["req_id"]]["subjects"]} for m in matches]})
    return out


def inputs_changed(conn, a: dict) -> list[str]:
    """What changed in the documents or the inventory since the assessment: its carried results may be out of date."""
    since = a["started_at"] or a["created_at"]
    notes = []
    before = {d["doc_id"]: d["sha256"] for d in a["snapshot"].get("documents", [])}
    now = {d["doc_id"]: d for d in documents(conn)}
    added = [d["title"] for i, d in now.items() if i not in before]
    removed = [i for i in before if i not in now]
    edited = [d["title"] for i, d in now.items() if i in before and before[i] != d["sha256"]]
    if added:
        notes.append(f"Documents added: {', '.join(added)}")
    if removed:
        notes.append(f"{len(removed)} document(s) removed")
    if edited:
        notes.append(f"Documents changed: {', '.join(edited)}")
    systems_changed = [s["code"] for s in systems(conn) if s["updated_at"] > since]
    if systems_changed:
        notes.append(f"AI systems added or changed in the inventory: {', '.join(systems_changed)}")
    return notes


CARRY = ("rating", "finding", "evidence", "suggested_fix", "draft_wording", "effort", "status", "verification", "decision",
         "fix_edited", "reviewer", "review_note", "decided_at", "owner", "jira_key", "task_state", "task_error")


def create_update(conn, based_on: int, recheck: dict[str, str], who: str) -> int:
    """A new assessment that re-checks the requirements in `recheck` ({req_id: reason}) and anything that now applies but was
    not assessed before (a new system, market or pack), and carries every other result over unchanged, decisions and Jira
    tasks included. Checks the person unticked last time stay out."""
    prev = assessment(conn, based_on)
    ctx = applicability(conn)
    prev_items = {(i["req_id"], i["system_code"]): i for i in items(conn, based_on)}
    excluded = {tuple(p) for p in prev["snapshot"].get("excluded_pairs", [])}
    applies = [r for r in ctx["rows"] if r["status"] == "applies" and (r["req_id"], r["system_code"]) not in excluded]
    to_assess, carried = [], []
    for r in applies:
        old = prev_items.get((r["req_id"], r["system_code"]))
        if r["req_id"] in recheck:
            to_assess.append({**r, "why": recheck[r["req_id"]], "old": old})
        elif old is None or old["rating"] is None:
            to_assess.append({**r, "why": "not assessed before" if old is None else "not assessed last time (the AI call failed)", "old": old})
        else:
            carried.append((r, old))
    if not to_assess:
        raise ValueError("Nothing to re-check: no requirement is affected and nothing new applies.")
    docs = documents(conn, with_text=True)
    batches = gaps.build_batches(to_assess, ctx["requirements"], ctx["systems"], docs, ctx["profile"])
    why = {(r["req_id"], r["system_code"]): r for r in to_assess}
    snapshot = {"systems": sorted(ctx["systems"]), "documents": [{"doc_id": d["doc_id"], "title": d["title"], "sha256": d["sha256"]} for d in docs],
                "packs": sorted(imported_packs(conn)), "uncovered_markets": ctx["uncovered"],
                "excluded": len(excluded), "excluded_pairs": [list(p) for p in excluded],
                "rechecked": len(to_assess), "carried": len(carried), "recheck_reasons": recheck}
    with conn.transaction():
        aid = conn.execute("""INSERT INTO reg.assessments (started_by, as_of, snapshot, based_on, kind)
                              VALUES (%s, %s, %s, %s, 'update') RETURNING assessment_id""",
                           (who, ctx["as_of"], Jsonb(snapshot), based_on)).fetchone()["assessment_id"]
        for b in batches:
            system = ctx["systems"].get(b["system_code"]) if b["system_code"] else None
            bid = conn.execute(
                """INSERT INTO reg.assessment_batches (assessment_id, system_id, subject, req_ids, passages)
                   VALUES (%s, %s, %s, %s, %s) RETURNING batch_id""",
                (aid, system["system_id"] if system else None, Jsonb(b["subject"]), b["req_ids"], Jsonb(b["passages"]))).fetchone()["batch_id"]
            for it in b["items"]:
                r = why[(it["req_id"], it["system_code"])]
                old = r["old"]
                previous = {k: old[k] for k in ("rating", "decision", "jira_key", "reviewer", "fix_edited", "suggested_fix")} if old else None
                conn.execute(
                    # A Jira task already made for this gap stays linked: the re-check updates the finding, it does not open
                    # a second task when the gap is accepted again.
                    """INSERT INTO reg.assessment_items (assessment_id, batch_id, req_id, system_id, subject_label, reason, owner,
                                                         recheck_reason, previous, jira_key, task_state)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (aid, bid, it["req_id"], system["system_id"] if system else None, subject_label(system), it["reason"],
                     (old or {}).get("owner") or (system or {}).get("owner") or None, r["why"], Jsonb(previous) if previous else None,
                     (old or {}).get("jira_key"), "created" if (old or {}).get("jira_key") else None))
        for r, old in carried:
            system = ctx["systems"].get(r["system_code"]) if r["system_code"] else None
            values = {k: (Jsonb(old[k]) if k in ("evidence", "verification") else old[k]) for k in CARRY}
            cols = ", ".join(CARRY)
            conn.execute(
                f"""INSERT INTO reg.assessment_items (assessment_id, req_id, system_id, subject_label, reason, carried_from, {cols})
                    VALUES (%(aid)s, %(req_id)s, %(system_id)s, %(label)s, %(reason)s, %(carried_from)s, {', '.join(f'%({k})s' for k in CARRY)})""",
                {**values, "aid": aid, "req_id": r["req_id"], "system_id": system["system_id"] if system else None,
                 "label": subject_label(system), "reason": r["reason"], "carried_from": old["carried_from"] or based_on})
        store.log(conn, who, "gap assessment", f"created update #{aid} of assessment #{based_on}",
                  {"rechecked": len(to_assess), "carried": len(carried), "calls": len(batches)})
    return aid
