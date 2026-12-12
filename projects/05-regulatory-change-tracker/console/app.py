"""Setup console: lets an organisation set up and run the tracker itself, in the browser, without editing SQL or the workflow.

Pages: overview and setup check · company profile · markets · controls (starter libraries, CSV) · sources (catalogue, test,
add) · settings · feedback (brief ratings, anonymous usage report) · activity (who changed what).
Sign-in: HTTP basic auth with CONSOLE_USER / CONSOLE_PASSWORD from .env.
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

import checks
import feedback
import store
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
    read_only: bool = field(default_factory=lambda: os.environ.get("CONSOLE_READ_ONLY", "").strip().lower() in ("1", "true", "yes"))
    feedback_repo: str = field(default_factory=lambda: os.environ.get("FEEDBACK_REPO", feedback.DEFAULT_REPO).strip() or feedback.DEFAULT_REPO)
    workflow_id: str = "regChangeTracker"
    migration: Path = field(default_factory=lambda: Path(os.environ.get("MIGRATION_SQL", "/init-db/03-self-serve.sql")))


cfg = Config()
app = FastAPI(title="Regulatory change tracker: setup console", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")
run_state = {"running": False, "last": None}


@app.on_event("startup")
def startup() -> None:
    if cfg.database_url and cfg.migration.exists():
        store.migrate(cfg.database_url, cfg.migration)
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
    if cfg.password.lower() in WEAK_PASSWORDS:
        return HTMLResponse(templates.get_template("no_password.html").render(), status_code=503)
    user = None
    header = request.headers.get("authorization", "")
    if header.lower().startswith("basic "):
        try:
            u, _, p = base64.b64decode(header[6:]).decode("utf-8").partition(":")
            if secrets.compare_digest(u, cfg.user) and secrets.compare_digest(p, cfg.password):
                user = u
        except Exception:
            pass
    if user is None:
        return Response("Sign in with CONSOLE_USER and CONSOLE_PASSWORD from your .env file.", status_code=401,
                        headers={"WWW-Authenticate": 'Basic realm="Reg Tracker setup", charset="UTF-8"'})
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
    blocking = [c for c in results if c["status"] == "fail"]
    return page(request, "overview.html", checks=results, blocking=blocking, waiting=waiting, run=run, run_state=run_state)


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
