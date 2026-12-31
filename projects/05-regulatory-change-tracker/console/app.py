"""Setup console: lets an organisation set up and run the tracker itself, in the browser, without editing SQL or the workflow.

Pages: overview and setup check · company profile · markets · controls (starter libraries, CSV) · sources (catalogue, test,
add) · settings · feedback (brief ratings, anonymous usage report) · activity (who changed what) · gap assessment (AI inventory,
documents, which requirements apply, the assessment and its reviewed gap register).
Sign-in: HTTP basic auth with CONSOLE_USER / CONSOLE_PASSWORD from .env, or, on a hosted install, a named login per person
from CONSOLE_USERS_FILE (see users.py and docs/hosting.md).
Read-only mode (CONSOLE_READ_ONLY=true, for a public demo): every page opens without signing in, and nothing can be changed.
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import threading
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, urlparse

import httpx
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import charts
import checks
import feedback
import gaps
import gaps_db
import store
import users
import validate

HERE = Path(__file__).parent
LIBRARIES = HERE / "libraries"
WEAK_PASSWORDS = {"", "change-me", "changeme", "password", "admin"}


@dataclass
class Config:
    database_url: str = field(default_factory=lambda: os.environ.get("DATABASE_URL", ""))
    n8n_database_url: str = field(default_factory=lambda: os.environ.get("N8N_DATABASE_URL", ""))
    n8n_internal_url: str = field(default_factory=lambda: os.environ.get("N8N_INTERNAL_URL", "http://n8n:5678"))
    n8n_public_url: str = field(default_factory=lambda: os.environ.get("N8N_PUBLIC_URL", "http://localhost:5678"))
    collector_url: str = field(default_factory=lambda: os.environ.get("COLLECTOR_URL", "http://collector:8000"))
    anthropic_api_key: str = field(default_factory=lambda: os.environ.get("ANTHROPIC_API_KEY", "").strip())
    nvidia_api_key: str = field(default_factory=lambda: os.environ.get("NVIDIA_API_KEY", "").strip())
    jira_credentials_set: bool = field(default_factory=lambda: bool(os.environ.get("JIRA_EMAIL", "").strip()
                                                                    and os.environ.get("JIRA_API_TOKEN", "").strip()))
    user: str = field(default_factory=lambda: os.environ.get("CONSOLE_USER", "admin").strip() or "admin")
    password: str = field(default_factory=lambda: os.environ.get("CONSOLE_PASSWORD", "").strip())
    timezone: str = field(default_factory=lambda: os.environ.get("TIMEZONE", "UTC").strip() or "UTC")
    users_file: str = field(default_factory=lambda: os.environ.get("CONSOLE_USERS_FILE", "").strip())
    # A cap on new gap assessments per day (0 = none): each one is a batch of AI calls on your key.
    max_assessments_per_day: int = field(default_factory=lambda: int(os.environ.get("MAX_ASSESSMENTS_PER_DAY", "0") or 0))
    read_only: bool = field(default_factory=lambda: os.environ.get("CONSOLE_READ_ONLY", "").strip().lower() in ("1", "true", "yes"))
    feedback_repo: str = field(default_factory=lambda: os.environ.get("FEEDBACK_REPO", feedback.DEFAULT_REPO).strip() or feedback.DEFAULT_REPO)
    workflow_id: str = "regChangeTracker"
    # Applied in order on every start, so existing installs upgrade (all are idempotent).
    migrations: list[Path] = field(default_factory=lambda: [Path(p.strip()) for p in os.environ.get(
        "MIGRATION_SQL", "/init-db/03-self-serve.sql,/init-db/04-gap-assessment.sql").split(",") if p.strip()])


cfg = Config()
logins = users.UsersFile(cfg.users_file or None)
app = FastAPI(title="Regulatory change tracker: setup console", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")
templates.env.globals.update(cite=charts.citation, law=charts.law_name, pal=charts.PALETTE)
run_state = {"running": False, "last": None}


@app.on_event("startup")
def startup() -> None:
    if cfg.database_url and all(m.exists() for m in cfg.migrations):
        for m in cfg.migrations:
            store.migrate(cfg.database_url, m)
        with store.connect(cfg.database_url) as conn:
            store.seed_public_url(conn, cfg.n8n_public_url)


# ── sign-in and cross-site protection ───────────────────────────────────────
@app.middleware("http")
async def guard(request: Request, call_next):
    if request.url.path.startswith("/static/") or request.url.path == "/health":
        return await call_next(request)
    if cfg.read_only:
        # Public demo: anyone may look, nobody may change anything (runs included).
        if request.method not in ("GET", "HEAD"):
            return HTMLResponse(templates.get_template("read_only.html").render(), status_code=403)
        request.state.user = "demo visitor"
        return await call_next(request)
    if logins.enabled:
        if not logins.users():
            return PlainTextResponse("No logins yet: add one with scripts/manage-users.sh add <name>.", status_code=503)
    elif cfg.password.lower() in WEAK_PASSWORDS:
        return HTMLResponse(templates.get_template("no_password.html").render(), status_code=503)
    user = None
    header = request.headers.get("authorization", "")
    if header.lower().startswith("basic "):
        try:
            u, _, p = base64.b64decode(header[6:]).decode("utf-8").partition(":")
            if logins.enabled:
                user = u if logins.check(u, p) else None
            elif secrets.compare_digest(u, cfg.user) and secrets.compare_digest(p, cfg.password):
                user = u
        except Exception:
            pass
    if user is None:
        hint = "Sign in with the login you were given." if logins.enabled else "Sign in with CONSOLE_USER and CONSOLE_PASSWORD from your .env file."
        return Response(hint, status_code=401, headers={"WWW-Authenticate": 'Basic realm="Reg Tracker", charset="UTF-8"'})
    if request.method == "POST":
        # The browser resends basic-auth credentials to any site's form, so only accept forms from this console.
        origin = request.headers.get("origin") or request.headers.get("referer") or ""
        if urlparse(origin).netloc != request.headers.get("host"):
            return PlainTextResponse("Refused: this form was not sent from the setup console.", status_code=403)
    request.state.user = user
    return await call_next(request)


def db():
    return store.connect(cfg.database_url)


def page(request: Request, name: str, **ctx) -> HTMLResponse:
    with db() as conn:
        settings = store.get_settings(conn)
    ctx.setdefault("ok", request.query_params.getlist("ok"))
    ctx.setdefault("err", request.query_params.getlist("err"))
    return templates.TemplateResponse(request, name, {"settings": settings, "public": settings["public_url"].rstrip("/"),
                                                      "path": request.url.path, "user": request.state.user,
                                                      "read_only": cfg.read_only, "version": feedback.VERSION, **ctx})


def back(path: str, ok: list[str] | str = (), err: list[str] | str = ()) -> RedirectResponse:
    ok = [ok] if isinstance(ok, str) else list(ok)
    err = [err] if isinstance(err, str) else list(err)
    q = "&".join([f"ok={quote(m)}" for m in ok] + [f"err={quote(m)}" for m in err])
    return RedirectResponse(f"{path}?{q}" if q else path, status_code=303)


@app.get("/health")
def health():
    return {"ok": True}


# ── overview ────────────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
def overview(request: Request):
    with db() as conn:
        results = checks.run_all(conn, cfg)
        waiting = store.waiting_for_review(conn)
        run = store.last_run(conn)
        latest = next((r for r in gaps_db.assessments(conn) if r["status"] == "done"), None)
        latest_summary = charts.summary(gaps_db.items(conn, latest["assessment_id"])) if latest else None
    blocking = [c for c in results if c["status"] == "fail"]
    ready = round(100 * sum(1 for c in results if c["status"] == "ok") / len(results)) if results else 0
    return page(request, "overview.html", checks=results, blocking=blocking, waiting=waiting, run=run, run_state=run_state,
                latest=latest, latest_summary=latest_summary, ready=ready)


@app.post("/mode")
def switch_mode(request: Request, mode: str = Form(...)):
    if mode not in ("demo", "own"):
        return back("/", err="Unknown mode.")
    with db() as conn:
        store.set_mode(conn, mode, request.state.user)
    if mode == "own":
        return back("/", ok="Switched to your organisation: the demo regulators are off. Next: your profile, controls and sources.")
    return back("/", ok="Switched to the demo: fictional regulators and the mock Jira are on.")


def _run_in_background(force: bool) -> None:
    run_state["running"] = True
    try:
        r = httpx.post(f"{cfg.n8n_internal_url}/webhook/reg/run", json={"trigger": "console", "force": force}, timeout=900)
        run_state["last"] = {"ok": r.status_code < 400, "status": r.status_code, "body": r.text[:2000]}
    except Exception as e:
        run_state["last"] = {"ok": False, "status": None, "body": f"{type(e).__name__}: {e}"}
    finally:
        run_state["running"] = False


@app.post("/run")
def run_now(request: Request, force: str = Form("")):
    if run_state["running"]:
        return back("/", err="A run is already in progress.")
    threading.Thread(target=_run_in_background, args=(force == "on",), daemon=True).start()
    with db() as conn:
        store.log(conn, request.state.user, "runs", "started a run", {"force": force == "on"})
    return back("/", ok="Run started. A run with changes takes 1–3 minutes; refresh this page to see it under Runs.")


# ── company profile ─────────────────────────────────────────────────────────
@app.get("/profile", response_class=HTMLResponse)
def profile_form(request: Request):
    with db() as conn:
        return page(request, "profile.html", profile=store.get_profile(conn), markets=store.markets(conn), errors=[])


@app.post("/profile", response_class=HTMLResponse)
async def profile_save(request: Request):
    form = await request.form()
    data = {k: form.get(k) for k in ("name", "sector", "ai_uses", "data_types", "description")}
    data["markets"], data["watch_markets"] = form.getlist("markets"), form.getlist("watch_markets")
    with db() as conn:
        p, errors = validate.profile(data, store.market_codes(conn))
        if errors:
            return page(request, "profile.html", profile=p, markets=store.markets(conn), errors=errors)
        store.save_profile(conn, p, request.state.user)
    return back("/profile", ok="Company profile saved. It applies from the next run.")


# ── markets ─────────────────────────────────────────────────────────────────
@app.get("/markets", response_class=HTMLResponse)
def markets_page(request: Request, edit: str = ""):
    with db() as conn:
        rows = store.markets(conn)
    current = next((m for m in rows if m["code"] == edit), None)
    return page(request, "markets.html", markets=rows, form=current or {}, errors=[], editing=bool(current))


@app.post("/markets", response_class=HTMLResponse)
async def market_save(request: Request):
    form = dict(await request.form())
    m, errors = validate.market(form)
    with db() as conn:
        if errors:
            return page(request, "markets.html", markets=store.markets(conn), form=m, errors=errors, editing=form.get("editing") == "1")
        store.save_market(conn, m, request.state.user)
    return back("/markets", ok=f"{m['name']} ({m['code']}) saved.")


@app.post("/markets/{code}/delete")
def market_delete(request: Request, code: str):
    with db() as conn:
        error = store.delete_market(conn, code, request.state.user)
    return back("/markets", err=error) if error else back("/markets", ok=f"{code} deleted.")


# ── controls ────────────────────────────────────────────────────────────────
def libraries() -> list[dict]:
    index = json.loads((LIBRARIES / "index.json").read_text(encoding="utf-8"))
    for lib in index:
        rows, _ = validate.controls_csv((LIBRARIES / lib["file"]).read_bytes(), owner_default="-")
        lib["count"] = len(rows)
    return index


@app.get("/controls", response_class=HTMLResponse)
def controls_page(request: Request):
    with db() as conn:
        rows = store.controls(conn)
    demo = [c for c in rows if c["control_id"] in store.DEMO_CONTROL_IDS and not c["framework"]]
    return page(request, "controls.html", controls=rows, libraries=libraries(), demo_count=len(demo), errors=[])


@app.get("/controls/export.csv")
def controls_export():
    with db() as conn:
        body = validate.controls_to_csv(store.controls(conn))
    return Response(body, media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="controls.csv"'})


@app.get("/controls/template.csv")
def controls_template():
    body = validate.controls_to_csv([{"control_id": "AI-RISK-01", "name": "AI risk assessment",
                                      "description": "Every AI system is risk-assessed before go-live and after major changes.",
                                      "domain": "AI governance", "owner": "Head of Data & AI", "framework": "", "framework_ref": ""}])
    return Response(body, media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="controls-template.csv"'})


@app.post("/controls/library")
def controls_library(request: Request, library: str = Form(...), owner: str = Form(""), overwrite: str = Form("")):
    lib = next((x for x in libraries() if x["id"] == library), None)
    if lib is None:
        return back("/controls", err="Choose a library.")
    owner = " ".join(owner.split())
    if not owner:
        return back("/controls", err="Enter an owner for the imported controls. You can change each control's owner afterwards.")
    rows, errors = validate.controls_csv((LIBRARIES / lib["file"]).read_bytes(), owner_default=owner)
    if errors:
        return back("/controls", err=errors[:5])
    with db() as conn:
        result = store.import_controls(conn, rows, request.state.user, lib["title"], overwrite == "on")
    msg = f"{lib['title']}: {len(result['added'])} added, {len(result['updated'])} updated"
    if result["skipped"]:
        msg += f", {len(result['skipped'])} already there and kept as they are"
    return back("/controls", ok=msg + ".")


@app.post("/controls/upload", response_class=HTMLResponse)
async def controls_upload(request: Request, file: UploadFile = File(...), overwrite: str = Form("")):
    raw = await file.read(2_000_001)
    if len(raw) > 2_000_000:
        return back("/controls", err="The file is larger than 2 MB.")
    rows, errors = validate.controls_csv(raw)
    if errors:
        with db() as conn:
            all_rows = store.controls(conn)
        demo = [c for c in all_rows if c["control_id"] in store.DEMO_CONTROL_IDS and not c["framework"]]
        return page(request, "controls.html", controls=all_rows, libraries=libraries(), demo_count=len(demo),
                    errors=[f"Nothing was imported from {file.filename}. Fix these and upload again:"] + errors[:30])
    with db() as conn:
        result = store.import_controls(conn, rows, request.state.user, f"upload {file.filename}", overwrite == "on")
    msg = f"{file.filename}: {len(result['added'])} added, {len(result['updated'])} updated"
    if result["skipped"]:
        msg += f", {len(result['skipped'])} existing IDs kept (tick \"replace\" to update them)"
    return back("/controls", ok=msg + ".")


@app.post("/controls/remove-demo")
def controls_remove_demo(request: Request):
    with db() as conn:
        demo = [c["control_id"] for c in store.controls(conn) if c["control_id"] in store.DEMO_CONTROL_IDS and not c["framework"]]
        gone, kept = store.delete_controls(conn, demo, request.state.user)
    msgs = [f"Removed {len(gone)} demo controls."]
    if kept:
        msgs.append(f"Kept {', '.join(kept)}: tasks refer to them.")
    return back("/controls", ok=msgs)


@app.get("/controls/new", response_class=HTMLResponse)
def control_new(request: Request):
    return page(request, "control_edit.html", control={}, is_new=True, errors=[])


@app.get("/controls/{control_id}", response_class=HTMLResponse)
def control_edit(request: Request, control_id: str):
    with db() as conn:
        c = store.get_control(conn, control_id)
    if c is None:
        return back("/controls", err=f"No control {control_id}.")
    return page(request, "control_edit.html", control=c, is_new=False, errors=[])


@app.post("/controls/save", response_class=HTMLResponse)
async def control_save(request: Request):
    form = dict(await request.form())
    is_new = form.get("is_new") == "1"
    c, errors = validate.control(form)
    with db() as conn:
        if not errors:
            error = store.save_control(conn, c, request.state.user, is_new)
            errors = [error] if error else []
    if errors:
        return page(request, "control_edit.html", control=c, is_new=is_new, errors=errors)
    return back("/controls", ok=f"{c['control_id']} saved.")


@app.post("/controls/{control_id}/delete")
def control_delete(request: Request, control_id: str):
    with db() as conn:
        gone, kept = store.delete_controls(conn, [control_id], request.state.user)
    if kept:
        return back("/controls", err=f"{control_id} has tasks, so it is kept for the audit trail.")
    return back("/controls", ok=f"{control_id} deleted.")


# ── sources ─────────────────────────────────────────────────────────────────
EXAMPLE_CONFIG = {
    "rss": {"fetch_pages": False, "max_items": 20},
    "json_api": {"list": "results", "url": "html_url", "title": "title", "date": "publication_date", "fetch_pages": True},
    "html_index": {"link_selector": "a", "max_items": 15},
    "html_page": {"ignore_patterns": ["^Last updated:"]},
}


def sources_page_ctx(conn, **extra):
    s = store.get_settings(conn)
    rows = [r for r in store.sources(conn) if s["mode"] == "demo" or not r["is_mock"]]
    groups: dict[str, list] = {}
    for r in rows:
        groups.setdefault(f"{r['market_name']} ({r['jurisdiction']})", []).append(r)
    profile = store.get_profile(conn)
    return {"groups": groups, "markets": store.markets(conn), "examples": EXAMPLE_CONFIG,
            "my_markets": set((profile or {}).get("markets", []) + (profile or {}).get("watch_markets", [])), **extra}


@app.get("/sources", response_class=HTMLResponse)
def sources_page(request: Request):
    with db() as conn:
        ctx = sources_page_ctx(conn, form={"method": "rss", "check_every_hours": 24,
                                           "config": json.dumps(EXAMPLE_CONFIG["rss"])}, errors=[], preview=None)
    return page(request, "sources.html", **ctx)


@app.post("/sources/{source_id}/update")
def source_update(request: Request, source_id: int, active: str = Form(""), every: int = Form(24)):
    every = min(max(every, 1), 168)
    with db() as conn:
        store.set_source(conn, source_id, request.state.user, active=active == "on", every=every)
    return back("/sources", ok="Saved. A source's first check is a baseline: it records what is there now and costs nothing.")


@app.post("/sources/{source_id}/delete")
def source_delete(request: Request, source_id: int):
    with db() as conn:
        error = store.delete_source(conn, source_id, request.state.user)
    return back("/sources", err=error) if error else back("/sources", ok="Source deleted.")


@app.post("/sources/new", response_class=HTMLResponse)
async def source_new(request: Request):
    form = dict(await request.form())
    with db() as conn:
        s, errors = validate.source(form, store.market_codes(conn))
        preview = None
        if not errors:
            try:
                r = httpx.post(f"{cfg.collector_url}/preview", json={"method": s["method"], "url": s["url"], "config": s["config"]}, timeout=90)
                preview = r.json()
            except Exception as e:
                preview = {"ok": False, "items": [], "samples": [], "error": f"The collector did not answer ({type(e).__name__})."}
        if errors or form.get("action") != "add" or not preview["ok"]:
            return page(request, "sources.html", **sources_page_ctx(conn, form=form, errors=errors, preview=preview))
        code = validate.source_code(s["jurisdiction"], s["regulator"], s["name"], {r["code"] for r in store.sources(conn)})
        store.add_source(conn, s, code, request.state.user)
    return back("/sources", ok=f"Added and switched on as {code}. Its first check will be a free baseline.")


# ── settings ────────────────────────────────────────────────────────────────
@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request):
    with db() as conn:
        return page(request, "settings.html", form=store.get_settings(conn), errors=[], jira_creds=cfg.jira_credentials_set)


@app.post("/settings", response_class=HTMLResponse)
async def settings_save(request: Request):
    form = dict(await request.form())
    with db() as conn:
        current = store.get_settings(conn)
        s, errors = validate.settings(form, current)
        if errors:
            return page(request, "settings.html", form={**current, **s}, errors=errors, jira_creds=cfg.jira_credentials_set)
        store.save_settings(conn, s, request.state.user)
    return back("/settings", ok="Settings saved. They apply from the next run.")


# ── feedback ────────────────────────────────────────────────────────────────
@app.get("/feedback", response_class=HTMLResponse)
def feedback_page(request: Request):
    with db() as conn:
        stats = store.feedback_stats(conn)
    report = feedback.build_report(stats)
    return page(request, "feedback.html", stats=stats, useful=feedback.usefulness(stats["useful"]), report=report,
                report_text=feedback.report_text(report), usage_url=feedback.usage_issue(report, cfg.feedback_repo),
                install_url=feedback.install_issue(report, cfg.feedback_repo), repo=cfg.feedback_repo)


# ── activity ────────────────────────────────────────────────────────────────
@app.get("/activity", response_class=HTMLResponse)
def activity_page(request: Request):
    with db() as conn:
        return page(request, "activity.html", rows=store.activity(conn))


# ── gap assessment (phase 4) ────────────────────────────────────────────────
# The organisation's AI inventory and documents, assessed against the requirements that apply to each AI system in each
# market. Code decides what applies (gaps.py); n8n workflow 02 asks the model and checks its quotes; a person decides.
assess_state: dict[int, bool] = {}


@app.get("/gaps", response_class=HTMLResponse)
def gaps_home(request: Request):
    with db() as conn:
        ctx = gaps_db.applicability(conn)
        imported = gaps_db.imported_packs(conn)
        docs = gaps_db.documents(conn)
        runs = gaps_db.assessments(conn)
        latest = next((r for r in runs if r["status"] == "done"), None)
        latest_summary = charts.summary(gaps_db.items(conn, latest["assessment_id"])) if latest else None
    counts = {s: sum(1 for r in ctx["rows"] if r["status"] == s) for s in ("applies", "upcoming", "not_applicable")}
    for r in runs:
        r["mix"] = charts.counts([{"rating": k} for k, n in (r["ratings"] or {}).items() for _ in range(n)])
    return page(request, "gaps.html", packs=gaps.load_packs(), imported=imported, systems=list(ctx["systems"].values()),
                documents=docs, counts=counts, uncovered=ctx["uncovered"], assessments=runs, running=assess_state,
                latest=latest, latest_summary=latest_summary)


@app.post("/gaps/packs")
def gaps_packs(request: Request, pack: str = Form(...), action: str = Form("import")):
    packs = {p["id"]: p for p in gaps.load_packs()}
    with db() as conn:
        if pack == "all":
            laws = [p for p in packs.values() if not p["voluntary"]]
            n = sum(gaps_db.import_pack(conn, p, request.state.user) for p in laws)
            return back("/gaps", ok=f"Imported {len(laws)} law packs ({n} requirements).")
        if pack not in packs:
            return back("/gaps", err="Unknown pack.")
        if action == "remove":
            gaps_db.remove_pack(conn, pack, request.state.user)
            return back("/gaps", ok=f"Removed {packs[pack]['title']}.")
        n = gaps_db.import_pack(conn, packs[pack], request.state.user)
    return back("/gaps", ok=f"Imported {packs[pack]['title']}: {n} requirements.")


@app.post("/gaps/demo")
def gaps_demo(request: Request, action: str = Form("load")):
    with db() as conn:
        if action == "remove":
            gaps_db.remove_demo(conn, request.state.user)
            return back("/gaps", ok="Removed the demo inventory and documents.")
        result = gaps_db.load_demo(conn, request.state.user)
    return back("/gaps", ok=f"Loaded the fictional Contoso Pay set: {result['systems']} AI systems, {result['documents']} documents, "
                            f"{result['packs']} requirement packs. Next: check what applies.")


# inventory
@app.get("/gaps/inventory", response_class=HTMLResponse)
def gaps_inventory(request: Request):
    with db() as conn:
        return page(request, "gap_inventory.html", systems=gaps_db.systems(conn), categories=gaps.USE_CATEGORIES,
                    columns=gaps.INVENTORY_COLUMNS, errors=[])


@app.get("/gaps/inventory/template.csv")
def gaps_inventory_template():
    return Response(gaps.inventory_template(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="ai-inventory-template.csv"'})


@app.get("/gaps/inventory/export.csv")
def gaps_inventory_export():
    import csv as _csv
    import io as _io
    out = _io.StringIO()
    w = _csv.writer(out)
    w.writerow(gaps.INVENTORY_COLUMNS)
    with db() as conn:
        for s in gaps_db.systems(conn):
            w.writerow([";".join(s[c]) if c == "markets" else ("yes" if s[c] else "no") if c in gaps.FLAGS else s[c]
                        for c in gaps.INVENTORY_COLUMNS])
    return Response(out.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="ai-inventory.csv"'})


@app.post("/gaps/inventory/upload", response_class=HTMLResponse)
async def gaps_inventory_upload(request: Request, file: UploadFile = File(...)):
    raw = await file.read(2_000_001)
    with db() as conn:
        if len(raw) > 2_000_000:
            return back("/gaps/inventory", err="The file is larger than 2 MB.")
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", errors="replace")
        rows, errors = gaps.parse_inventory(text, gaps_db.known_markets(conn))
        if errors:
            return page(request, "gap_inventory.html", systems=gaps_db.systems(conn), categories=gaps.USE_CATEGORIES,
                        columns=gaps.INVENTORY_COLUMNS,
                        errors=[f"Nothing was imported from {file.filename}. Fix these and upload again:"] + errors[:30])
        added, updated = gaps_db.save_systems(conn, rows, request.state.user)
    return back("/gaps/inventory", ok=f"{file.filename}: {added} AI systems added, {updated} updated.")


@app.post("/gaps/inventory/{code}/delete")
def gaps_inventory_delete(request: Request, code: str):
    with db() as conn:
        gaps_db.delete_system(conn, code, request.state.user)
    return back("/gaps/inventory", ok=f"Deleted {code}.")


# documents
@app.get("/gaps/documents", response_class=HTMLResponse)
def gaps_documents(request: Request):
    with db() as conn:
        return page(request, "gap_documents.html", documents=gaps_db.documents(conn), systems=gaps_db.systems(conn),
                    doc_types=gaps.DOC_TYPES)


@app.post("/gaps/documents/upload")
async def gaps_documents_upload(request: Request, file: UploadFile = File(...), title: str = Form(""), doc_type: str = Form("policy"),
                                system_code: str = Form("")):
    raw = await file.read(gaps.MAX_UPLOAD + 1)
    if len(raw) > gaps.MAX_UPLOAD:
        return back("/gaps/documents", err="The file is larger than 10 MB.")
    if doc_type not in gaps.DOC_TYPES:
        return back("/gaps/documents", err="Choose a document type.")
    try:
        text = gaps.extract_text(file.filename or "", raw)
    except ValueError as e:
        return back("/gaps/documents", err=f"{file.filename}: {e}")
    except Exception as e:
        return back("/gaps/documents", err=f"{file.filename}: could not read the file ({type(e).__name__}).")
    if len(text.strip()) < 50:
        return back("/gaps/documents", err=f"{file.filename}: no text found.")
    title = " ".join(title.split()) or Path(file.filename or "document").stem
    with db() as conn:
        gaps_db.add_document(conn, title, doc_type, file.filename or "", text, system_code or None, request.state.user)
    return back("/gaps/documents", ok=f"Uploaded {title}: {len(text):,} characters of text, {len(gaps.split_passages(0, title, text))} passages.")


@app.get("/gaps/documents/{doc_id}", response_class=HTMLResponse)
def gaps_document_view(request: Request, doc_id: int):
    with db() as conn:
        d = gaps_db.document(conn, doc_id)
    if d is None:
        return back("/gaps/documents", err="Document not found.")
    return page(request, "gap_document.html", doc=d, passages=gaps.split_passages(d["doc_id"], d["title"], d["text"]))


@app.post("/gaps/documents/{doc_id}/delete")
def gaps_document_delete(request: Request, doc_id: int):
    with db() as conn:
        gaps_db.delete_document(conn, doc_id, request.state.user)
    return back("/gaps/documents", ok="Document deleted.")


# applicability and assessments
@app.get("/gaps/applicability", response_class=HTMLResponse)
def gaps_applicability(request: Request):
    with db() as conn:
        ctx = gaps_db.applicability(conn)
        n_docs = len(gaps_db.documents(conn))
    by_subject: dict[str, list] = {}
    for r in ctx["rows"]:
        by_subject.setdefault(r["system_code"] or "", []).append(r)
    order = [""] + sorted(c for c in by_subject if c)
    return page(request, "gap_applicability.html", ctx=ctx, by_subject=[(c, by_subject[c]) for c in order if c in by_subject],
                n_docs=n_docs, categories=gaps.USE_CATEGORIES)


def _assess_in_background(assessment_id: int) -> None:
    assess_state[assessment_id] = True
    try:
        r = httpx.post(f"{cfg.n8n_internal_url}/webhook/reg/assess", json={"assessment_id": assessment_id}, timeout=3600)
        if r.status_code >= 400:
            with db() as conn:
                gaps_db.fail(conn, assessment_id, f"n8n answered {r.status_code}: {r.text[:500]}")
    except Exception as e:
        with db() as conn:
            gaps_db.fail(conn, assessment_id, f"{type(e).__name__}: {e}")
    finally:
        assess_state.pop(assessment_id, None)


def _launch(assessment_id: int) -> bool:
    with db() as conn:
        if not gaps_db.start(conn, assessment_id):
            return False
    threading.Thread(target=_assess_in_background, args=(assessment_id,), daemon=True).start()
    return True


def _over_daily_cap(conn) -> str | None:
    if cfg.max_assessments_per_day <= 0:
        return None
    n = conn.execute("SELECT count(*) AS n FROM reg.assessments WHERE created_at >= date_trunc('day', now())").fetchone()["n"]
    if n >= cfg.max_assessments_per_day:
        return (f"Today's limit of {cfg.max_assessments_per_day} assessment(s) is used up, to keep the AI bill in check. "
                "Try again tomorrow, or raise MAX_ASSESSMENTS_PER_DAY.")
    return None


@app.post("/gaps/assess")
async def gaps_assess(request: Request):
    form = await request.form()
    selected = set()
    for v in form.getlist("sel"):
        req_id, _, code = str(v).partition("|")
        selected.add((req_id, code or None))
    with db() as conn:
        if not gaps_db.documents(conn):
            return back("/gaps/applicability", err="Upload at least one document first: the assessment rates your documents.")
        if over := _over_daily_cap(conn):
            return back("/gaps/applicability", err=over)
        try:
            aid = gaps_db.create_assessment(conn, selected, request.state.user)
        except ValueError as e:
            return back("/gaps/applicability", err=str(e))
    _launch(aid)
    return back(f"/gaps/assessments/{aid}", ok="Assessment started. It takes a few minutes; this page refreshes until it finishes.")


@app.get("/gaps/assessments/{aid}", response_class=HTMLResponse)
def gaps_assessment(request: Request, aid: int, view: str = "overview"):
    with db() as conn:
        a = gaps_db.assessment(conn, aid)
        if a is None:
            return back("/gaps", err="Assessment not found.")
        rows = gaps_db.items(conn, aid)
        reqs = {r["req_id"]: r for r in gaps_db.requirements(conn)}
    counts = {k: sum(1 for i in rows if i["rating"] == k) for k in gaps.RATINGS}
    counts["error"] = sum(1 for i in rows if i["status"] == "error")
    counts["flagged"] = sum(1 for i in rows if i["status"] == "flagged")
    counts["open"] = sum(1 for i in rows if i["rating"] in gaps.OPEN_RATINGS and i["decision"] != "dismissed")
    counts["decided"] = sum(1 for i in rows if i["decision"] != "open" and i["rating"] in gaps.OPEN_RATINGS)
    counts["to_review"] = sum(1 for i in rows if i["decision"] == "open" and i["rating"] in gaps.OPEN_RATINGS)
    if view == "met":
        shown = [i for i in rows if i["rating"] == "met"]
    elif view == "all":
        shown = rows
    else:
        view = view if view in ("overview", "gaps", "themes") else "overview"
        shown = [i for i in rows if i["rating"] in gaps.OPEN_RATINGS or i["status"] == "error"]
    themes = gaps.crosswalk(rows, reqs)
    with db() as conn:
        latest = gaps_db.latest_in_chain(conn, aid)
        since = gaps_db.law_changes_since(conn, a) if a["status"] == "done" and latest else []
        changed = gaps_db.inputs_changed(conn, a) if a["status"] == "done" and latest else []
        tasks = gaps_db.tasks_outstanding(conn, aid)
        newer = conn.execute("SELECT assessment_id FROM reg.assessments WHERE based_on = %s ORDER BY 1 DESC LIMIT 1", (aid,)).fetchone()
        profile = gaps_db.profile(conn)
    counts["carried"] = sum(1 for i in rows if i["carried_from"])
    return page(request, "gap_assessment.html", a=a, items=shown, counts=counts, view=view, themes=themes,
                ratings=gaps.RATINGS, theme_labels=gaps.THEMES, running=assess_state.get(aid, False),
                since=since, changed=changed, tasks=tasks, newer=newer, s=charts.summary(rows), themes_n=len(themes), profile=profile)


@app.post("/gaps/assessments/{aid}/retry")
def gaps_retry(request: Request, aid: int):
    with db() as conn:
        n = gaps_db.retry_errors(conn, aid, request.state.user)
    _launch(aid)
    return back(f"/gaps/assessments/{aid}", ok=f"Retrying {n} failed call(s). Everything already assessed is kept.")


def _tasks_in_background(assessment_id: int) -> None:
    """Asks workflow 02 to create Jira tasks for the accepted gaps that have none yet. It answers at once; the keys (or the
    error) are written to the database, and the assessment page shows them."""
    try:
        httpx.post(f"{cfg.n8n_internal_url}/webhook/reg/gap-tasks", json={"assessment_id": assessment_id}, timeout=30)
    except Exception:
        pass                                            # the page offers "Create the missing Jira tasks" again


@app.post("/gaps/items/{item_id}/decide")
def gaps_decide(request: Request, item_id: int, decision: str = Form(...), fix: str = Form(""), note: str = Form(""),
                owner: str = Form(""), aid: int = Form(...), view: str = Form("gaps")):
    if decision == "dismissed" and not note.strip():
        return back(f"/gaps/assessments/{aid}?view={view}#item-{item_id}", err="Say why you are dismissing this gap: the note goes in the audit trail.")
    with db() as conn:
        ok = gaps_db.decide(conn, item_id, decision, fix, note, request.state.user, owner)
    if not ok:
        return back(f"/gaps/assessments/{aid}?view={view}", err="That item cannot be decided yet.")
    if decision == "accepted":
        threading.Thread(target=_tasks_in_background, args=(aid,), daemon=True).start()
    return RedirectResponse(f"/gaps/assessments/{aid}?view={quote(view)}#item-{item_id}", status_code=303)


@app.post("/gaps/assessments/{aid}/tasks")
def gaps_tasks(request: Request, aid: int):
    threading.Thread(target=_tasks_in_background, args=(aid,), daemon=True).start()
    return back(f"/gaps/assessments/{aid}", ok="Creating the missing Jira tasks. Refresh in a few seconds to see their keys.")


@app.post("/gaps/assessments/{aid}/update")
async def gaps_update(request: Request, aid: int):
    """Re-checks the requirements the person ticked (those approved law changes are about) and anything new; carries the rest."""
    form = await request.form()
    wanted = {str(v) for v in form.getlist("req")}
    with db() as conn:
        a = gaps_db.assessment(conn, aid)
        if a is None or a["status"] != "done" or not gaps_db.latest_in_chain(conn, aid):
            return back(f"/gaps/assessments/{aid}", err="Only the latest finished assessment can be updated.")
        if over := _over_daily_cap(conn):
            return back(f"/gaps/assessments/{aid}", err=over)
        reasons: dict[str, str] = {}
        for c in gaps_db.law_changes_since(conn, a):
            for m in c["matches"]:
                if m["req_id"] in wanted and m["req_id"] not in reasons:
                    reasons[m["req_id"]] = (f"law change approved {c['reviewed_at']:%Y-%m-%d}: {c['title']} ({c['jurisdiction']}), "
                                            f"about {', '.join(m['words'])}")
        try:
            new = gaps_db.create_update(conn, aid, reasons, request.state.user)
        except ValueError as e:
            return back(f"/gaps/assessments/{aid}", err=str(e))
    _launch(new)
    return back(f"/gaps/assessments/{new}", ok=f"Update started from assessment #{aid}: only the affected and new requirements go to the AI; "
                                               "everything else, decisions and Jira tasks included, is carried over.")


def _report_ctx(conn, aid: int) -> dict | None:
    a = gaps_db.assessment(conn, aid)
    if a is None:
        return None
    rows = gaps_db.items(conn, aid)
    reqs = {r["req_id"]: r for r in gaps_db.requirements(conn)}
    return {"a": a, "items": rows, "profile": gaps_db.profile(conn), "themes": gaps.crosswalk(rows, reqs),
            "ratings": gaps.RATINGS, "counts": {k: sum(1 for i in rows if i["rating"] == k) for k in gaps.RATINGS},
            "packs": {p["id"]: p for p in gaps.load_packs()}, "s": charts.summary(rows)}


@app.get("/gaps/assessments/{aid}/report", response_class=HTMLResponse)
def gaps_report(request: Request, aid: int):
    with db() as conn:
        ctx = _report_ctx(conn, aid)
    if ctx is None:
        return back("/gaps", err="Assessment not found.")
    return templates.TemplateResponse(request, "gap_report.html", {**ctx, "version": feedback.VERSION})


@app.get("/gaps/assessments/{aid}/export.csv")
def gaps_export(aid: int):
    import csv as _csv
    import io as _io
    out = _io.StringIO()
    w = _csv.writer(out)
    w.writerow(["priority", "rating", "decision", "subject", "jurisdiction", "framework", "ref", "requirement", "finding", "evidence",
                "suggested_fix", "draft_wording", "effort", "why_it_applies", "check", "reviewer", "review_note", "owner", "jira_key",
                "carried_from"])
    with db() as conn:
        for i in gaps_db.items(conn, aid):
            w.writerow([i["priority"] or "", i["rating"] or i["status"], i["decision"], i["subject_label"], i["jurisdiction"], i["framework"],
                        i["ref"], i["title"], i["finding"] or "", " | ".join(f"[{e['title']}] {e['quote']}" for e in i["evidence"]),
                        i["fix_edited"] or i["suggested_fix"] or "", i["draft_wording"] or "", i["effort"] or "", i["reason"],
                        "; ".join(i["verification"].get("removed", [])), i["reviewer"] or "", i["review_note"] or "",
                        i["owner"] or "", i["jira_key"] or "", i["carried_from"] or ""])
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="gap-assessment-{aid}.csv"'})


@app.get("/gaps/assessments/{aid}/export.xlsx")
def gaps_export_xlsx(aid: int):
    import xlsx_export
    with db() as conn:
        ctx = _report_ctx(conn, aid)
    if ctx is None:
        return back("/gaps", err="Assessment not found.")
    data = xlsx_export.workbook(ctx["a"], ctx["items"], ctx["profile"] or {}, ctx["themes"], gaps.RATINGS, ctx["packs"])
    name = "".join(ch if ch.isalnum() else "-" for ch in (ctx["profile"] or {}).get("name", "assessment").lower()).strip("-")
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}-gap-assessment-{aid}.xlsx"'})


@app.get("/gaps/assessments/{aid}/data.json")
def gaps_json(aid: int):
    with db() as conn:
        a = gaps_db.assessment(conn, aid)
        if a is None:
            return Response('{"error": "not found"}', status_code=404, media_type="application/json")
        rows = gaps_db.items(conn, aid)
    keep = ("item_id", "req_id", "system_code", "subject_label", "jurisdiction", "rating", "status", "decision", "priority",
            "finding", "evidence", "suggested_fix", "draft_wording", "effort", "verification", "reason", "owner", "jira_key",
            "task_state", "task_error", "carried_from", "recheck_reason", "previous")
    body = {"assessment": {k: a[k] for k in ("assessment_id", "status", "provider", "model", "usage", "error", "progress", "snapshot",
                                             "based_on", "kind")},
            "items": [{k: i[k] for k in keep} for i in rows]}
    return Response(json.dumps(body, default=str), media_type="application/json")
