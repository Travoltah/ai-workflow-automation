"""Database reads and writes for the setup console. Every change is recorded in reg.config_changes (who, what, when)."""
from __future__ import annotations

import json
import time
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

# The 20 controls of the fictional demo company (init-db/02-reference-data.sql).
DEMO_CONTROL_IDS = (
    "AI-INVENTORY", "AI-RISK-ASSESS", "AI-TRANSPARENCY", "AI-HUMAN-OVERSIGHT", "AI-MONITORING", "MODEL-EXPLAIN",
    "CREDIT-ADVERSE-ACTION", "ADM-REGISTER", "PRIVACY-NOTICE", "DPIA", "RECORDS-OF-PROCESSING", "CONSENT-MGMT", "DSAR",
    "DATA-RETENTION", "BREACH-NOTIFY", "BREACH-LOG", "BIOMETRIC-DATA", "KYC-IDV", "CROSS-BORDER", "DPA-REGISTRATION",
)
DEMO_PROFILE_MARK = "(fictional)"
MOCK_JIRA = "http://mock-jira:8089"


def connect(url: str) -> psycopg.Connection:
    return psycopg.connect(url, row_factory=dict_row, autocommit=True)


def migrate(url: str, sql_file: Path, wait_seconds: int = 90) -> None:
    """Applies the idempotent self-serve migration, waiting for the database's first-start scripts to finish."""
    sql = "\n".join(line for line in sql_file.read_text(encoding="utf-8").splitlines() if not line.startswith("\\"))
    deadline = time.time() + wait_seconds
    while True:
        try:
            with connect(url) as conn:
                if conn.execute("SELECT to_regclass('reg.sources') AS t").fetchone()["t"] is None:
                    raise RuntimeError("schema not created yet")
                with conn.transaction():
                    conn.execute(sql)
                return
        except Exception:
            if time.time() > deadline:
                raise
            time.sleep(2)


def log(conn, who: str, area: str, action: str, detail: dict | None = None) -> None:
    conn.execute("INSERT INTO reg.config_changes (who, area, action, detail) VALUES (%s, %s, %s, %s)",
                 (who, area, action, Jsonb(detail or {})))


def activity(conn, limit: int = 200) -> list[dict]:
    return conn.execute("SELECT * FROM reg.config_changes ORDER BY change_id DESC LIMIT %s", (limit,)).fetchall()


# ── settings and mode ───────────────────────────────────────────────────────
SETTING_FIELDS = ("llm_provider", "triage_model", "analysis_model", "max_briefs", "jira_enabled", "jira_base_url", "jira_project_key",
                  "jira_issue_type", "slack_webhook_url", "public_url")


def get_settings(conn) -> dict:
    return conn.execute("SELECT * FROM reg.settings WHERE id = 1").fetchone()


def save_settings(conn, s: dict, who: str) -> None:
    before = get_settings(conn)
    changed = {k: s[k] for k in SETTING_FIELDS if s[k] != before[k]}
    if not changed:
        return
    sets = ", ".join(f"{k} = %({k})s" for k in changed)
    conn.execute(f"UPDATE reg.settings SET {sets}, updated_at = now(), updated_by = %(who)s WHERE id = 1", {**changed, "who": who})
    if "slack_webhook_url" in changed:                 # never write the secret into the log
        changed["slack_webhook_url"] = "(set)" if changed["slack_webhook_url"] else "(removed)"
    log(conn, who, "settings", "updated", changed)


def seed_public_url(conn, url: str) -> None:
    """On a fresh install, point the review and report links at n8n's real address."""
    if url:
        conn.execute("UPDATE reg.settings SET public_url = %s WHERE id = 1 AND updated_by IS NULL", (url.rstrip("/"),))


def set_mode(conn, mode: str, who: str) -> None:
    with conn.transaction():
        if mode == "own":
            conn.execute("UPDATE reg.sources SET active = false WHERE is_mock")
            conn.execute("""UPDATE reg.settings SET mode = 'own', updated_at = now(), updated_by = %s,
                              jira_enabled = CASE WHEN jira_base_url = %s THEN false ELSE jira_enabled END,
                              jira_base_url = CASE WHEN jira_base_url = %s THEN '' ELSE jira_base_url END
                            WHERE id = 1""", (who, MOCK_JIRA, MOCK_JIRA))
        else:
            conn.execute("UPDATE reg.sources SET active = true WHERE is_mock")
            conn.execute("""UPDATE reg.settings SET mode = 'demo', jira_enabled = true, jira_base_url = %s,
                              updated_at = now(), updated_by = %s WHERE id = 1""", (MOCK_JIRA, who))
        log(conn, who, "mode", f"switched to {'my organisation' if mode == 'own' else 'demo'}")


# ── company profile and markets ─────────────────────────────────────────────
def get_profile(conn) -> dict | None:
    return conn.execute("SELECT * FROM reg.company_profile WHERE id = 1").fetchone()


def save_profile(conn, p: dict, who: str) -> None:
    conn.execute("""INSERT INTO reg.company_profile (id, name, sector, markets, watch_markets, ai_uses, data_types, description)
                    VALUES (1, %(name)s, %(sector)s, %(markets)s, %(watch_markets)s, %(ai_uses)s, %(data_types)s, %(description)s)
                    ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, sector = EXCLUDED.sector, markets = EXCLUDED.markets,
                      watch_markets = EXCLUDED.watch_markets, ai_uses = EXCLUDED.ai_uses, data_types = EXCLUDED.data_types,
                      description = EXCLUDED.description""", p)
    log(conn, who, "profile", "updated", {"name": p["name"], "markets": p["markets"], "watch_markets": p["watch_markets"]})


def markets(conn) -> list[dict]:
    return conn.execute("""SELECT j.*, (SELECT count(*) FROM reg.sources s WHERE s.jurisdiction = j.code) AS sources,
                                  (SELECT count(*) FROM reg.sources s WHERE s.jurisdiction = j.code AND s.active) AS active_sources
                           FROM reg.jurisdictions j ORDER BY j.name""").fetchall()


def market_codes(conn) -> set[str]:
    return {r["code"] for r in conn.execute("SELECT code FROM reg.jurisdictions").fetchall()}


def save_market(conn, m: dict, who: str) -> None:
    existed = conn.execute("SELECT 1 FROM reg.jurisdictions WHERE code = %s", (m["code"],)).fetchone()
    conn.execute("""INSERT INTO reg.jurisdictions (code, name, legal_note) VALUES (%(code)s, %(name)s, %(legal_note)s)
                    ON CONFLICT (code) DO UPDATE SET name = EXCLUDED.name, legal_note = EXCLUDED.legal_note""", m)
    log(conn, who, "markets", "updated" if existed else "added", {"code": m["code"], "name": m["name"]})


def delete_market(conn, code: str, who: str) -> str | None:
    """Returns an error message, or None when deleted."""
    if conn.execute("SELECT 1 FROM reg.sources WHERE jurisdiction = %s", (code,)).fetchone():
        return f"{code} has sources. Delete or move them first."
    p = get_profile(conn)
    if p and (code in p["markets"] or code in p["watch_markets"]):
        return f"{code} is in your company profile. Remove it there first."
    conn.execute("DELETE FROM reg.jurisdictions WHERE code = %s", (code,))
    log(conn, who, "markets", "deleted", {"code": code})
    return None


# ── controls ────────────────────────────────────────────────────────────────
def controls(conn) -> list[dict]:
    return conn.execute("""SELECT c.*, (SELECT count(*) FROM reg.tasks t WHERE t.control_id = c.control_id) AS tasks
                           FROM reg.controls c ORDER BY c.domain, c.control_id""").fetchall()


def get_control(conn, control_id: str) -> dict | None:
    return conn.execute("SELECT * FROM reg.controls WHERE control_id = %s", (control_id,)).fetchone()


def save_control(conn, c: dict, who: str, is_new: bool) -> str | None:
    if is_new and get_control(conn, c["control_id"]):
        return f"A control with the ID {c['control_id']} already exists. Choose another ID or edit that control."
    conn.execute("""INSERT INTO reg.controls (control_id, name, description, domain, owner, framework, framework_ref)
                    VALUES (%(control_id)s, %(name)s, %(description)s, %(domain)s, %(owner)s, %(framework)s, %(framework_ref)s)
                    ON CONFLICT (control_id) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description,
                      domain = EXCLUDED.domain, owner = EXCLUDED.owner, framework = EXCLUDED.framework,
                      framework_ref = EXCLUDED.framework_ref""", c)
    log(conn, who, "controls", "added" if is_new else "updated", {"control_id": c["control_id"], "owner": c["owner"]})
    return None


def delete_controls(conn, ids: list[str], who: str) -> tuple[list[str], list[str]]:
    """Deletes controls that no task refers to. Returns (deleted, kept because tasks refer to them)."""
    used = {r["control_id"] for r in conn.execute("SELECT DISTINCT control_id FROM reg.tasks WHERE control_id = ANY(%s)", (ids,)).fetchall()}
    gone = [i for i in ids if i not in used]
    if gone:
        conn.execute("DELETE FROM reg.controls WHERE control_id = ANY(%s)", (gone,))
        log(conn, who, "controls", "deleted", {"control_ids": gone})
    return gone, sorted(used)


def import_controls(conn, rows: list[dict], who: str, source: str, overwrite: bool) -> dict:
    """Adds controls; existing IDs are updated only when overwrite is set. All rows in one transaction."""
    added, updated, skipped = [], [], []
    with conn.transaction():
        existing = {r["control_id"] for r in conn.execute("SELECT control_id FROM reg.controls").fetchall()}
        for c in rows:
            if c["control_id"] in existing and not overwrite:
                skipped.append(c["control_id"])
                continue
            conn.execute("""INSERT INTO reg.controls (control_id, name, description, domain, owner, framework, framework_ref)
                            VALUES (%(control_id)s, %(name)s, %(description)s, %(domain)s, %(owner)s, %(framework)s, %(framework_ref)s)
                            ON CONFLICT (control_id) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description,
                              domain = EXCLUDED.domain, owner = EXCLUDED.owner, framework = EXCLUDED.framework,
                              framework_ref = EXCLUDED.framework_ref""", c)
            (updated if c["control_id"] in existing else added).append(c["control_id"])
        log(conn, who, "controls", f"imported from {source}", {"added": len(added), "updated": len(updated), "skipped": len(skipped)})
    return {"added": added, "updated": updated, "skipped": skipped}


# ── sources ─────────────────────────────────────────────────────────────────
def sources(conn) -> list[dict]:
    return conn.execute("""SELECT s.*, j.name AS market_name,
                                  (SELECT count(*) FROM reg.documents d WHERE d.source_id = s.source_id) AS documents
                           FROM reg.sources s JOIN reg.jurisdictions j ON j.code = s.jurisdiction
                           ORDER BY j.name, s.is_mock, s.regulator, s.name""").fetchall()


def get_source(conn, source_id: int) -> dict | None:
    return conn.execute("SELECT * FROM reg.sources WHERE source_id = %s", (source_id,)).fetchone()


def set_source(conn, source_id: int, who: str, active: bool | None = None, every: int | None = None) -> None:
    s = get_source(conn, source_id)
    if s is None:
        return
    if active is not None and active != s["active"]:
        conn.execute("UPDATE reg.sources SET active = %s WHERE source_id = %s", (active, source_id))
        log(conn, who, "sources", "switched on" if active else "switched off", {"code": s["code"]})
    if every is not None and every != s["check_every_hours"]:
        conn.execute("UPDATE reg.sources SET check_every_hours = %s WHERE source_id = %s", (every, source_id))
        log(conn, who, "sources", "check frequency changed", {"code": s["code"], "hours": every})


def add_source(conn, s: dict, code: str, who: str) -> int:
    row = conn.execute("""INSERT INTO reg.sources (code, jurisdiction, regulator, name, method, url, config, topics, is_mock, active,
                                                     check_every_hours, added_in_console)
                          VALUES (%s, %s, %s, %s, %s, %s, %s, %s, false, true, %s, true) RETURNING source_id""",
                       (code, s["jurisdiction"], s["regulator"], s["name"], s["method"], s["url"], Jsonb(s["config"]), s["topics"],
                        s["check_every_hours"])).fetchone()
    log(conn, who, "sources", "added", {"code": code, "url": s["url"], "method": s["method"]})
    return row["source_id"]


def delete_source(conn, source_id: int, who: str) -> str | None:
    s = get_source(conn, source_id)
    if s is None:
        return None
    if not s["added_in_console"]:
        return "Built-in sources can't be deleted: switch it off instead."
    if conn.execute("SELECT 1 FROM reg.documents WHERE source_id = %s LIMIT 1", (source_id,)).fetchone() or \
       conn.execute("SELECT 1 FROM reg.source_checks WHERE source_id = %s LIMIT 1", (source_id,)).fetchone():
        return "This source has already been checked, so its history is kept for the audit trail. Switch it off instead."
    conn.execute("DELETE FROM reg.sources WHERE source_id = %s", (source_id,))
    log(conn, who, "sources", "deleted", {"code": s["code"]})
    return None


# ── runs and review ─────────────────────────────────────────────────────────
def last_run(conn) -> dict | None:
    return conn.execute("SELECT * FROM reg.runs ORDER BY run_id DESC LIMIT 1").fetchone()


def waiting_for_review(conn) -> int:
    return conn.execute("SELECT count(*) AS n FROM reg.changes WHERE status IN ('analysed', 'flagged')").fetchone()["n"]


def workflow_state(n8n_url: str, workflow_id: str) -> dict | None:
    """The workflow's row in n8n's own database: does it exist, and is it published (active)?"""
    with connect(n8n_url) as conn:
        return conn.execute("SELECT id, name, active FROM workflow_entity WHERE id = %s", (workflow_id,)).fetchone()


def as_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


# ── feedback ────────────────────────────────────────────────────────────────
def feedback_stats(conn) -> dict:
    """Counts for the Feedback page and the anonymous usage report. Nothing identifying is selected here
    except in recent_ratings, which is shown on the page only and never put in the report."""
    s = get_settings(conn)
    p = get_profile(conn) or {"markets": [], "watch_markets": []}
    one = lambda sql, *a: conn.execute(sql, a).fetchone()  # noqa: E731
    out = {k: s[k] for k in ("mode", "llm_provider", "triage_model", "analysis_model", "jira_enabled")}
    out["slack_enabled"] = bool(s["slack_webhook_url"])
    out["markets"], out["watch_markets"] = list(p["markets"]), list(p["watch_markets"])
    out["days_since_first_run"] = one("SELECT coalesce(extract(day FROM now() - min(started_at))::int, 0) AS d FROM reg.runs")["d"]
    c = one("SELECT count(*) AS total, count(*) FILTER (WHERE framework IS NULL) AS own FROM reg.controls")
    out["controls_total"], out["controls_own"] = c["total"], c["own"]
    out["controls_by_framework"] = {r["framework"]: r["n"] for r in conn.execute(
        "SELECT framework, count(*) AS n FROM reg.controls WHERE framework IS NOT NULL GROUP BY 1 ORDER BY 1")}
    src = one("""SELECT count(*) FILTER (WHERE active) AS active,
                        count(*) FILTER (WHERE active AND NOT added_in_console) AS catalogue,
                        count(*) FILTER (WHERE active AND added_in_console) AS own,
                        count(*) FILTER (WHERE active AND last_status = 'error') AS failing FROM reg.sources""")
    out.update(sources_active=src["active"], sources_catalogue=src["catalogue"], sources_own=src["own"], sources_failing=src["failing"])
    out["sources_by_method"] = {r["method"]: r["n"] for r in conn.execute(
        "SELECT method, count(*) AS n FROM reg.sources WHERE active GROUP BY 1 ORDER BY 1")}
    r = one("""SELECT count(*) AS runs, coalesce(sum(changes_detected), 0) AS changes, coalesce(sum(changes_relevant), 0) AS relevant,
                      coalesce(sum(cost_usd), 0) AS cost FROM reg.runs WHERE started_at > now() - interval '30 days'""")
    out.update(runs_30d=r["runs"], changes_30d=r["changes"], relevant_30d=r["relevant"], cost_30d=r["cost"])
    b = one("""SELECT count(*) FILTER (WHERE brief IS NOT NULL) AS briefs,
                      count(*) FILTER (WHERE brief IS NOT NULL AND verification->>'passed' = 'false') AS flagged,
                      count(*) FILTER (WHERE status = 'approved') AS approved, count(*) FILTER (WHERE status = 'dismissed') AS dismissed
                 FROM reg.changes""")
    out.update(briefs_analysed=b["briefs"] - b["flagged"], briefs_flagged=b["flagged"], approved=b["approved"], dismissed=b["dismissed"])
    out["useful"] = {r["brief_useful"]: r["n"] for r in conn.execute(
        "SELECT brief_useful, count(*) AS n FROM reg.changes WHERE brief_useful IS NOT NULL GROUP BY 1")}
    out["recent_ratings"] = conn.execute(
        """SELECT c.change_id, d.title, s.jurisdiction, c.brief_useful, c.review_note, c.reviewed_by, c.reviewed_at, c.status
             FROM reg.changes c JOIN reg.documents d USING (doc_id) JOIN reg.sources s USING (source_id)
            WHERE c.brief_useful IS NOT NULL ORDER BY c.reviewed_at DESC LIMIT 20""").fetchall()
    return out
