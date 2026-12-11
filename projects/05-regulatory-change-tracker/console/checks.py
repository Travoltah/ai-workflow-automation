"""The setup check: is every part of the tracker working, and is it set up for this organisation?

Each check returns {key, label, status, detail, fix} where status is ok | warn | fail and fix is a console page.
"fail" blocks runs or approvals; "warn" means it runs, but not as well as it should.
"""
from __future__ import annotations

import datetime as dt
import time
from zoneinfo import ZoneInfo

import httpx

import store

_key_cache: dict = {}          # the API key check calls the AI provider; cache it for 10 minutes


def _check(key, label, status, detail, fix=None):
    return {"key": key, "label": label, "status": status, "detail": detail, "fix": fix}


def http_ok(url: str, timeout: float = 4) -> tuple[bool, str]:
    try:
        r = httpx.get(url, timeout=timeout)
        return r.status_code < 400, f"HTTP {r.status_code}"
    except Exception as e:
        return False, type(e).__name__


PROVIDERS = {   # label, .env variable, models endpoint, host
    "anthropic": ("Anthropic", "ANTHROPIC_API_KEY", "https://api.anthropic.com/v1/models", "api.anthropic.com"),
    "nvidia": ("NVIDIA", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1/models", "integrate.api.nvidia.com"),
}


def ai_key(provider: str, api_key: str, models: list[str], ttl: int = 600) -> tuple[str, str]:
    """Checks the provider's key and that the chosen model IDs exist, with its free models endpoint."""
    name, var, url, host = PROVIDERS[provider]
    if not api_key:
        return "fail", f"{var} is empty in .env. Add your key, then run: docker compose up -d"
    cache_key = (provider, api_key[-6:], tuple(models))
    hit = _key_cache.get(cache_key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    try:
        if provider == "anthropic":
            r = httpx.get(url, params={"limit": 1000}, timeout=8, headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"})
        else:
            r = httpx.get(url, timeout=8, headers={"Authorization": f"Bearer {api_key}"})
        if r.status_code in (401, 403):
            result = ("fail", f"{name} rejected the API key. Check {var} in .env, then run: docker compose up -d")
        elif r.status_code >= 400:
            result = ("warn", f"Could not check the key: {name} answered HTTP {r.status_code}.")
        else:
            available = {m["id"] for m in r.json().get("data", [])}
            missing = [m for m in models if m not in available]
            result = (("fail", f"The key works, but these model IDs don't exist for it: {', '.join(missing)}. Fix them in Settings.")
                      if missing else ("ok", f"Key accepted; {', '.join(dict.fromkeys(models))} available."))
    except Exception as e:
        result = ("warn", f"Could not reach {host} ({type(e).__name__}). Runs need internet access.")
    _key_cache[cache_key] = (time.time(), result)
    return result


def next_run(timezone: str, hour: int = 7) -> dt.datetime:
    tz = ZoneInfo(timezone)
    now = dt.datetime.now(tz)
    at = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    return at if at > now else at + dt.timedelta(days=1)


def run_all(conn, cfg) -> list[dict]:
    settings = store.get_settings(conn)
    own = settings["mode"] == "own"
    out = [_check("database", "Database", "ok", "Connected.")]

    ok, why = http_ok(f"{cfg.collector_url}/health")
    out.append(_check("collector", "Collector service", "ok" if ok else "fail",
                      "Running." if ok else f"Not answering ({why}). Run: docker compose up -d"))

    ok, why = http_ok(f"{cfg.n8n_internal_url}/healthz")
    out.append(_check("n8n", "n8n", "ok" if ok else "fail",
                      "Running." if ok else f"Not answering ({why}). Run: docker compose up -d"))

    try:
        wf = store.workflow_state(cfg.n8n_database_url, cfg.workflow_id)
        if wf is None:
            out.append(_check("workflow", "Workflow", "fail", "Not imported. Run: docker compose up -d (the setup step imports it)."))
        elif not wf["active"]:
            out.append(_check("workflow", "Workflow", "fail", "Imported but switched off: the schedule and the review pages won't work. "
                              "Run: docker compose up -d, or publish it in n8n."))
        else:
            out.append(_check("workflow", "Workflow", "ok", "Published: the daily schedule and the review and report pages are live."))
    except Exception as e:
        out.append(_check("workflow", "Workflow", "warn", f"Could not read n8n's database ({type(e).__name__})."))

    provider = settings.get("llm_provider") or "anthropic"
    key = cfg.nvidia_api_key if provider == "nvidia" else cfg.anthropic_api_key
    status, detail = ai_key(provider, key, [settings["triage_model"], settings["analysis_model"]])
    out.append(_check("ai_key", f"{PROVIDERS[provider][0]} API key", status, detail, "/settings" if "model" in detail else None))

    profile = store.get_profile(conn)
    if profile is None:
        out.append(_check("profile", "Company profile", "fail", "Not set.", "/profile"))
    elif store.DEMO_PROFILE_MARK in profile["name"]:
        out.append(_check("profile", "Company profile", "warn" if own else "ok",
                          f"Still the demo company ({profile['name']})." + (" Enter your own." if own else ""), "/profile"))
    else:
        out.append(_check("profile", "Company profile", "ok",
                          f"{profile['name']}: operates in {', '.join(profile['markets'])}"
                          + (f", watches {', '.join(profile['watch_markets'])}" if profile["watch_markets"] else "") + ".", "/profile"))

    controls = store.controls(conn)
    demo_left = [c for c in controls if c["control_id"] in store.DEMO_CONTROL_IDS and not c["framework"]]
    no_owner = [c for c in controls if not c["owner"].strip()]
    if not controls:
        out.append(_check("controls", "Controls", "fail", "No controls: briefs can't say what to change. Import a starter library.", "/controls"))
    elif no_owner:
        out.append(_check("controls", "Controls", "warn", f"{len(no_owner)} control(s) have no owner.", "/controls"))
    elif own and len(demo_left) == len(controls):
        out.append(_check("controls", "Controls", "warn", "Only the demo company's controls. Import a starter library or upload your own.", "/controls"))
    else:
        out.append(_check("controls", "Controls", "ok", f"{len(controls)} controls across {len({c['domain'] for c in controls})} domains.", "/controls"))

    srcs = store.sources(conn)
    active = [s for s in srcs if s["active"]]
    real_active = [s for s in active if not s["is_mock"]]
    failing = [s for s in active if s["last_status"] == "error"]
    if not active or (own and not real_active):
        out.append(_check("sources", "Sources", "fail", "No sources switched on: nothing will be checked. Pick some from the catalogue.", "/sources"))
    elif failing:
        out.append(_check("sources", "Sources", "warn",
                          f"{len(failing)} of {len(active)} switched-on sources failed at their last check: "
                          + ", ".join(s["code"] for s in failing[:5]) + ".", "/sources"))
    else:
        markets = sorted({s["jurisdiction"] for s in active})
        out.append(_check("sources", "Sources", "ok", f"{len(active)} switched on, in {', '.join(markets)}"
                          + (" (demo regulators)." if not real_active else "."), "/sources"))
        if profile:
            uncovered = sorted(set(profile["markets"]) - set(markets))
            if uncovered:
                out[-1] = _check("sources", "Sources", "warn",
                                 f"{len(active)} switched on, but none for {', '.join(uncovered)}, where you operate.", "/sources")

    if not settings["jira_enabled"] or not settings["jira_base_url"]:
        out.append(_check("jira", "Jira", "warn", "Off: approving a change records the decision but creates no tasks. Optional.", "/settings"))
    elif settings["jira_base_url"] == store.MOCK_JIRA:
        out.append(_check("jira", "Jira", "warn" if own else "ok", "Using the mock Jira (demo)." + (" Set your Jira in Settings, or switch it off." if own else ""), "/settings"))
    elif not cfg.jira_credentials_set:
        out.append(_check("jira", "Jira", "fail", "Jira is on, but JIRA_EMAIL and JIRA_API_TOKEN are not set in .env. Set them, then run: docker compose up -d", "/settings"))
    else:
        out.append(_check("jira", "Jira", "ok", f"Tasks go to project {settings['jira_project_key']} at {settings['jira_base_url']}.", "/settings"))

    run = store.last_run(conn)
    when = next_run(cfg.timezone).strftime("%a %d %b, %H:%M")
    if run is None:
        out.append(_check("runs", "Runs", "warn", f"No run yet. The first one is a free baseline. Next scheduled run: {when} ({cfg.timezone}). "
                          "Or use Run now."))
    elif run["finished_at"] is None:
        age = dt.datetime.now(dt.timezone.utc) - run["started_at"]
        stuck = age > dt.timedelta(minutes=30)
        out.append(_check("runs", "Runs", "fail" if stuck else "warn",
                          f"Run {run['run_id']} started {run['started_at']:%d %b %H:%M} UTC and "
                          + ("never finished: open n8n → Executions to see the step that failed. " if stuck else "is still running. ")
                          + f"Next scheduled run: {when}."))
    else:
        out.append(_check("runs", "Runs", "ok", f"Last run {run['run_id']}: {run['started_at']:%d %b %H:%M} UTC, "
                          f"{run['sources_checked']} sources, {run['changes_detected']} changes, ${float(run['cost_usd']):.2f}. "
                          f"Next scheduled run: {when} ({cfg.timezone})."))
    return out
