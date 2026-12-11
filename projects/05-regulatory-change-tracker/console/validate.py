"""Validation for everything a person enters in the setup console. Pure functions: no database, no network.

Each function returns (clean_value, errors). An empty error list means the value can be saved.
Error messages are written for the person filling in the form: what is wrong and how to fix it.
"""
from __future__ import annotations

import csv
import io
import json
import re

CONTROL_ID = re.compile(r"^[A-Z0-9][A-Z0-9._-]{1,40}$")
MARKET_CODE = re.compile(r"^[A-Z]{2}(-[A-Z0-9]{1,3})?$")          # EU, US, ZA, US-CA
MODEL_ID = re.compile(r"^[a-z0-9][a-z0-9._/:\-]{2,80}$")        # claude-haiku-5-5, nvidia/nemotron-3-ultra-550b-a55b
# Triage and brief models suggested for each AI provider.
PROVIDER_MODELS = {"anthropic": ("claude-haiku-5-5", "claude-opus-5-5"), "nvidia": ("nvidia/nemotron-3-ultra-550b-a55b", "nvidia/nemotron-3-ultra-550b-a55b")}
JIRA_KEY = re.compile(r"^[A-Z][A-Z0-9_]{1,9}$")
METHODS = ("rss", "json_api", "html_index", "html_page")
MAX_CSV_ROWS = 500

CONTROL_FIELDS = ("control_id", "name", "description", "domain", "owner")
CONTROL_OPTIONAL = ("framework", "framework_ref")


def lines(text: str | None) -> list[str]:
    """One value per line (or comma-separated), trimmed, empty lines and duplicates removed, order kept."""
    out: list[str] = []
    for part in re.split(r"[\n,]", text or ""):
        part = " ".join(part.split())
        if part and part.lower() not in (x.lower() for x in out):
            out.append(part)
    return out


def is_url(value: str, https_only: bool = False) -> bool:
    return bool(re.match(r"^https://[^\s/$.?#].[^\s]*$" if https_only else r"^https?://[^\s/$.?#][^\s]*$", value or ""))


# ── company profile ─────────────────────────────────────────────────────────
def profile(form: dict, known_markets: set[str]) -> tuple[dict, list[str]]:
    p = {
        "name": (form.get("name") or "").strip(),
        "sector": (form.get("sector") or "").strip(),
        "markets": [m for m in form.get("markets", []) if m],
        "watch_markets": [m for m in form.get("watch_markets", []) if m],
        "ai_uses": lines(form.get("ai_uses")),
        "data_types": lines(form.get("data_types")),
        "description": (form.get("description") or "").strip(),
    }
    errors = []
    if not p["name"]:
        errors.append("Enter your organisation's name.")
    if not p["sector"]:
        errors.append("Enter your sector, for example \"Insurance: motor and health\".")
    if not p["markets"]:
        errors.append("Choose at least one market where you operate. Changes there get the highest priority.")
    unknown = sorted(set(p["markets"] + p["watch_markets"]) - known_markets)
    if unknown:
        errors.append(f"Unknown market code(s): {', '.join(unknown)}. Add them on the Markets page first.")
    both = sorted(set(p["markets"]) & set(p["watch_markets"]))
    if both:
        errors.append(f"{', '.join(both)} is both a market and a watch market. Choose one.")
    if len(p["description"]) < 40:
        errors.append("Describe what your organisation does in a sentence or two (at least 40 characters). "
                      "The AI uses this to judge whether a change matters to you.")
    return p, errors


# ── markets ─────────────────────────────────────────────────────────────────
def market(form: dict) -> tuple[dict, list[str]]:
    m = {"code": (form.get("code") or "").strip().upper(), "name": (form.get("name") or "").strip(),
         "legal_note": " ".join((form.get("legal_note") or "").split())}
    errors = []
    if not MARKET_CODE.match(m["code"]):
        errors.append("The market code must be two capital letters (ZA, KE, CA), optionally with a region (US-CA).")
    if not m["name"]:
        errors.append("Enter the market's name.")
    if len(m["legal_note"]) < 30:
        errors.append("Write a short note on how law works in this market (at least 30 characters): the main laws, "
                      "the regulator, and whether its guidance is binding. The AI uses it to judge what a publication means.")
    return m, errors


# ── controls ────────────────────────────────────────────────────────────────
def control(form: dict) -> tuple[dict, list[str]]:
    c = {k: " ".join((form.get(k) or "").split()) for k in CONTROL_FIELDS + CONTROL_OPTIONAL}
    c["control_id"] = c["control_id"].upper()
    errors = []
    if not CONTROL_ID.match(c["control_id"]):
        errors.append("The control ID must be 2–41 characters: capital letters, digits, '.', '_' or '-' (for example DPIA or AI-RISK-01).")
    for k, label in (("name", "a name"), ("description", "a description"), ("domain", "a domain, such as Privacy"),
                     ("owner", "an owner: the person or role who acts on changes")):
        if not c[k]:
            errors.append(f"Enter {label}.")
    for k in CONTROL_OPTIONAL:
        c[k] = c[k] or None
    return c, errors


def controls_csv(raw: bytes, owner_default: str = "") -> tuple[list[dict], list[str]]:
    """Parses an uploaded control library. Every row must be valid, or nothing is imported."""
    try:
        text = raw.decode("utf-8-sig")              # Excel adds a byte-order mark
    except UnicodeDecodeError:
        return [], ["The file is not UTF-8 text. In Excel, use Save As → CSV UTF-8."]
    reader = csv.DictReader(io.StringIO(text))
    headers = [h.strip().lower() for h in (reader.fieldnames or [])]
    reader.fieldnames = headers
    needed = [f for f in CONTROL_FIELDS if f != "owner" or not owner_default]
    missing = [f for f in needed if f not in headers]
    if missing:
        return [], [f"The CSV is missing the column(s): {', '.join(missing)}. "
                    f"Required: {', '.join(CONTROL_FIELDS)}; optional: {', '.join(CONTROL_OPTIONAL)}."]
    rows, errors, seen = [], [], set()
    for n, row in enumerate(reader, start=2):        # row 1 is the header
        if n - 1 > MAX_CSV_ROWS:
            return [], [f"The file has more than {MAX_CSV_ROWS} controls. Split it into smaller files."]
        if not any((v or "").strip() for v in row.values() if isinstance(v, str)):
            continue
        row = {k: (v if isinstance(v, str) else "") for k, v in row.items() if k}
        if owner_default and not (row.get("owner") or "").strip():
            row["owner"] = owner_default
        c, errs = control(row)
        if c["control_id"] in seen:
            errs.append(f"{c['control_id']} appears more than once.")
        seen.add(c["control_id"])
        errors += [f"Row {n}: {e}" for e in errs]
        rows.append(c)
    if not rows and not errors:
        errors.append("The file has no controls.")
    return rows, errors


def controls_to_csv(rows: list[dict]) -> str:
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=list(CONTROL_FIELDS + CONTROL_OPTIONAL), extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k) or "" for k in CONTROL_FIELDS + CONTROL_OPTIONAL})
    return out.getvalue()


# ── sources ─────────────────────────────────────────────────────────────────
CONFIG_KEYS = {"max_items": int, "fetch_pages": bool, "ignore_patterns": list, "link_selector": str,
               "list": str, "url": str, "title": str, "date": str, "text": str}


def source(form: dict, known_markets: set[str]) -> tuple[dict, list[str]]:
    s = {
        "jurisdiction": (form.get("jurisdiction") or "").strip().upper(),
        "regulator": " ".join((form.get("regulator") or "").split()),
        "name": " ".join((form.get("name") or "").split()),
        "method": (form.get("method") or "").strip(),
        "url": (form.get("url") or "").strip(),
        "topics": lines(form.get("topics")),
        "check_every_hours": form.get("check_every_hours") or "24",
    }
    errors = []
    if s["jurisdiction"] not in known_markets:
        errors.append("Choose the market this source belongs to.")
    if not s["regulator"]:
        errors.append("Enter the regulator or publisher.")
    if not s["name"]:
        errors.append("Enter a name for this source, for example \"News\" or \"Guidance: AI and data protection\".")
    if s["method"] not in METHODS:
        errors.append("Choose how to read the source: RSS/Atom feed, JSON API, index page or single page.")
    if not is_url(s["url"]):
        errors.append("Enter the source's full URL, starting with https://.")
    try:
        s["check_every_hours"] = int(s["check_every_hours"])
        if not 1 <= s["check_every_hours"] <= 168:
            raise ValueError
    except ValueError:
        errors.append("Check every: choose between 1 and 168 hours.")
    cfg, cfg_errors = source_config(form.get("config") or "{}")
    s["config"] = cfg
    errors += cfg_errors
    if s["method"] == "html_index" and not cfg.get("link_selector"):
        errors.append("An index page needs a link selector in the settings, for example {\"link_selector\": \"a.document\"}.")
    if s["method"] == "json_api" and "list" not in cfg:
        errors.append("A JSON API needs a field mapping, for example {\"list\": \"results\", \"url\": \"html_url\", \"title\": \"title\", "
                      "\"date\": \"publication_date\"}. Use \"list\": \"\" when the response is the list itself.")
    return s, errors


def source_config(raw: str) -> tuple[dict, list[str]]:
    try:
        cfg = json.loads(raw or "{}")
    except json.JSONDecodeError as e:
        return {}, [f"Source settings are not valid JSON ({e.msg} at line {e.lineno}, column {e.colno})."]
    if not isinstance(cfg, dict):
        return {}, ["Source settings must be a JSON object, in curly braces."]
    errors = []
    for k, v in cfg.items():
        kind = CONFIG_KEYS.get(k)
        if kind is None:
            errors.append(f"Unknown source setting \"{k}\". Allowed: {', '.join(CONFIG_KEYS)}.")
        elif kind is int and (not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 100):
            errors.append(f"\"{k}\" must be a whole number from 1 to 100.")
        elif kind is not int and not isinstance(v, kind):
            errors.append(f"\"{k}\" must be a {kind.__name__}.")
    for p in cfg.get("ignore_patterns", []) if isinstance(cfg.get("ignore_patterns"), list) else []:
        try:
            re.compile(str(p))
        except re.error as e:
            errors.append(f"Ignore pattern \"{p}\" is not a valid regular expression: {e}.")
    return cfg, errors


def source_code(jurisdiction: str, regulator: str, name: str, taken: set[str]) -> str:
    """A short, unique, readable code such as za-info-regulator-news."""
    words = re.findall(r"[a-z0-9]+", f"{regulator} {name}".lower())
    base = "-".join([jurisdiction.lower()] + words)[:48].rstrip("-")
    code, n = base, 2
    while code in taken:
        code, n = f"{base}-{n}", n + 1
    return code


# ── settings ────────────────────────────────────────────────────────────────
def settings(form: dict, current: dict) -> tuple[dict, list[str]]:
    s = {
        "llm_provider": (form.get("llm_provider") or current.get("llm_provider") or "anthropic").strip(),
        "triage_model": (form.get("triage_model") or "").strip(),
        "analysis_model": (form.get("analysis_model") or "").strip(),
        "max_briefs": form.get("max_briefs") or "",
        "jira_enabled": form.get("jira_enabled") in ("on", "true", "1", True),
        "jira_base_url": (form.get("jira_base_url") or "").strip().rstrip("/"),
        "jira_project_key": (form.get("jira_project_key") or "").strip().upper(),
        "jira_issue_type": (form.get("jira_issue_type") or "").strip() or "Task",
        "public_url": (form.get("public_url") or "").strip().rstrip("/"),
    }
    # The Slack URL is a secret: the form never shows it. Blank keeps the current one; "clear" removes it.
    slack = (form.get("slack_webhook_url") or "").strip()
    s["slack_webhook_url"] = "" if form.get("slack_clear") in ("on", "true", "1") else (slack or current.get("slack_webhook_url", ""))
    errors = []
    if s["llm_provider"] not in PROVIDER_MODELS:
        errors.append("AI provider: choose Anthropic or NVIDIA.")
    else:
        # Switching provider with the old provider's suggested models left in place: use the new provider's.
        old = PROVIDER_MODELS.get(current.get("llm_provider") or "anthropic")
        if s["llm_provider"] != (current.get("llm_provider") or "anthropic") and old and (s["triage_model"], s["analysis_model"]) == old:
            s["triage_model"], s["analysis_model"] = PROVIDER_MODELS[s["llm_provider"]]
    for k, label in (("triage_model", "Triage model"), ("analysis_model", "Brief model")):
        if not MODEL_ID.match(s[k]):
            errors.append(f"{label}: enter a model ID such as claude-haiku-5-5 or nvidia/nemotron-3-ultra-550b-a55b.")
    try:
        s["max_briefs"] = int(s["max_briefs"])
        if not 0 <= s["max_briefs"] <= 50:
            raise ValueError
    except ValueError:
        errors.append("Briefs per run: enter a whole number from 0 to 50.")
    if s["jira_enabled"]:
        if not is_url(s["jira_base_url"]):
            errors.append("Jira URL: enter your Jira site, such as https://your-company.atlassian.net, or switch Jira off.")
        if not JIRA_KEY.match(s["jira_project_key"]):
            errors.append("Jira project key: 2–10 capital letters or digits, starting with a letter (for example REG).")
    if s["slack_webhook_url"] and not is_url(s["slack_webhook_url"], https_only=True):
        errors.append("Slack webhook: paste the full https:// URL from Slack, or leave it blank.")
    if not is_url(s["public_url"]):
        errors.append("Address of n8n: the URL people use to open n8n, such as http://localhost:5678.")
    return s, errors
