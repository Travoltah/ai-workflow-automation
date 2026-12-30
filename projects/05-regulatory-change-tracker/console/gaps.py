"""Governance gap assessment (phase 4): everything that is decided by code, not by the model.

  - the AI inventory: CSV columns, parsing and checks
  - documents: text extraction (Markdown, text, Word, PDF) and splitting into quotable passages
  - requirement packs: loading the regional packs in console/packs/
  - applicability: which requirements apply to the organisation and to each AI system in each market, with the reason
  - batches: what one model call assesses, and the passages it may quote
  - the gap register: priority, and the crosswalk that groups gaps one action can close

The model only rates requirements against the passages it is given (n8n workflow 02); code checks its quotes.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import re
from pathlib import Path

HERE = Path(__file__).parent
PACKS = HERE / "packs"

# ── the AI inventory ────────────────────────────────────────────────────────
# use_category → (label, EU AI Act high-risk reference or None, note shown when it is not high-risk on that ground)
USE_CATEGORIES: dict[str, tuple[str, str | None, str]] = {
    "creditworthiness": ("Creditworthiness assessment or credit scoring of people", "Annex III 5(b)", ""),
    "insurance_pricing_life_health": ("Risk assessment and pricing for life or health insurance", "Annex III 5(c)", ""),
    "employment": ("Recruitment, hiring, promotion, task allocation or monitoring of workers", "Annex III 4", ""),
    "education": ("Education and training: admission, assessment, proctoring", "Annex III 3", ""),
    "essential_public_services": ("Eligibility for public benefits and essential public services", "Annex III 5(a)", ""),
    "emergency_triage": ("Emergency call triage and dispatch", "Annex III 5(d)", ""),
    "biometric_identification": ("Remote biometric identification", "Annex III 1(a)", ""),
    "biometric_categorisation": ("Biometric categorisation or emotion recognition", "Annex III 1(b)–(c)", ""),
    "critical_infrastructure": ("Safety component of critical infrastructure", "Annex III 2", ""),
    "law_enforcement_migration_justice": ("Law enforcement, migration, border control, justice or elections", "Annex III 6–8", ""),
    "fraud_detection": ("Detecting financial fraud", None,
                        "AI used to detect financial fraud is excluded from Annex III 5(b), so it is not high-risk on that ground."),
    "biometric_verification": ("Biometric verification (confirming a person is who they claim to be)", None,
                               "Biometric verification whose only purpose is to confirm identity is excluded from Annex III 1(a)."),
    "customer_service": ("Customer service or chatbot", None, ""),
    "content_generation": ("Generating text, images, audio or video", None, ""),
    "marketing": ("Marketing, personalisation or recommendations", None, ""),
    "internal_productivity": ("Internal productivity (search, summaries, coding)", None, ""),
    "analytics": ("Analytics and forecasting not about individuals", None, ""),
    "other": ("Other", None, ""),
}
ROLES = ("provider", "deployer", "both")
STATUSES = ("live", "pilot", "planned", "retired")
FLAGS = ("personal_data", "special_category_data", "automated_decisions", "interacts_with_people", "generates_content")
FLAG_LABELS = {
    "personal_data": "processes personal data",
    "special_category_data": "processes special category data (such as biometric or health data)",
    "automated_decisions": "makes solely automated decisions with significant effects",
    "interacts_with_people": "interacts directly with people",
    "generates_content": "generates content",
}
NOT_FLAG_LABELS = {
    "personal_data": "no personal data",
    "special_category_data": "no special category data",
    "automated_decisions": "no solely automated decisions",
    "interacts_with_people": "does not interact directly with people",
    "generates_content": "does not generate content",
}
INVENTORY_COLUMNS = ("code", "name", "purpose", "role", "use_category", "markets", "affected_people", *FLAGS,
                     "human_oversight", "dpia_reference", "owner", "status", "notes")
CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")
TRUE = {"yes", "y", "true", "1", "x"}
FALSE = {"no", "n", "false", "0", ""}


def is_high_risk(system: dict) -> bool:
    return USE_CATEGORIES.get(system.get("use_category", "other"), USE_CATEGORIES["other"])[1] is not None


def inventory_template() -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(INVENTORY_COLUMNS)
    w.writerow(["CREDIT-01", "Loan approval model", "Decides small loan applications and limits", "both", "creditworthiness",
                "EU;ZA", "Loan applicants", "yes", "no", "yes", "no", "no",
                "Loans over 500 are reviewed by a credit officer", "DPIA-2025-03", "Head of Credit Risk", "live", ""])
    return out.getvalue()


def parse_inventory(text: str, known_markets: set[str]) -> tuple[list[dict], list[str]]:
    """Parses an inventory CSV. Returns (systems, errors); systems is empty when there is any error, so nothing is half-imported."""
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if not reader.fieldnames:
        return [], ["The file is empty."]
    headers = [h.strip().lower() for h in reader.fieldnames]
    missing = [c for c in ("code", "name", "role", "markets") if c not in headers]
    if missing:
        return [], [f"Missing column(s): {', '.join(missing)}. Download the template to see every column."]
    systems, errors, seen = [], [], set()
    for n, raw in enumerate(reader, start=2):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        if not any(row.values()):
            continue
        where = f"Row {n}"
        s = {c: row.get(c, "") for c in INVENTORY_COLUMNS}
        if not CODE_RE.match(s["code"]):
            errors.append(f"{where}: code must be 1–40 letters, digits, '.', '_' or '-'.")
        elif s["code"].upper() in seen:
            errors.append(f"{where}: code {s['code']} appears twice.")
        seen.add(s["code"].upper())
        where = f"Row {n} ({s['code'] or 'no code'})"
        if not s["name"]:
            errors.append(f"{where}: name is empty.")
        s["role"] = s["role"].lower()
        if s["role"] not in ROLES:
            errors.append(f"{where}: role must be provider, deployer or both (provider: you built it or sell it under your name).")
        s["use_category"] = (s["use_category"] or "other").lower()
        if s["use_category"] not in USE_CATEGORIES:
            errors.append(f"{where}: use_category '{s['use_category']}' is not one of: {', '.join(USE_CATEGORIES)}.")
        s["markets"] = sorted({m.strip().upper() for m in re.split(r"[;,|/ ]+", s["markets"]) if m.strip()})
        unknown = [m for m in s["markets"] if m not in known_markets]
        if not s["markets"]:
            errors.append(f"{where}: markets is empty (use codes such as EU;ZA).")
        elif unknown:
            errors.append(f"{where}: unknown market code(s) {', '.join(unknown)}. Add them on the Markets page first.")
        for f in FLAGS:
            v = s[f].lower()
            if v in TRUE:
                s[f] = True
            elif v in FALSE:
                s[f] = False
            else:
                errors.append(f"{where}: {f} must be yes or no.")
        s["status"] = (s["status"] or "live").lower()
        if s["status"] not in STATUSES:
            errors.append(f"{where}: status must be live, pilot, planned or retired.")
        if s.get("special_category_data") is True:
            s["personal_data"] = True
        systems.append(s)
    if not systems and not errors:
        errors.append("The file has no AI systems.")
    return ([] if errors else systems), errors


def inventory_passage(system: dict) -> dict:
    """The inventory entry as a passage the model may quote, so a gap the inventory itself records can be shown."""
    cat = USE_CATEGORIES.get(system["use_category"], USE_CATEGORIES["other"])[0]
    lines = [f"AI inventory entry {system['code']}: {system['name']}.",
             f"Purpose: {system.get('purpose') or 'not recorded'}.",
             f"Role: {system['role']}. Use: {cat}. Markets: {', '.join(system['markets'])}. Status: {system.get('status', 'live')}.",
             f"Affected people: {system.get('affected_people') or 'not recorded'}.",
             "Characteristics: " + ("; ".join(FLAG_LABELS[f] for f in FLAGS if system.get(f)) or "none recorded") + ".",
             f"Human oversight: {system.get('human_oversight') or 'not recorded'}.",
             f"DPIA reference: {system.get('dpia_reference') or 'none recorded'}.",
             f"Owner: {system.get('owner') or 'not recorded'}."]
    if system.get("notes"):
        lines.append(f"Notes: {system['notes']}.")
    return {"ref": f"INV-{system['code']}", "doc_id": None, "title": "AI inventory", "text": "\n".join(lines)}


def inventory_summary_passage(systems: list[dict]) -> dict:
    lines = [f"The AI inventory lists {len(systems)} AI system(s):"]
    lines += [f"- {s['code']}: {s['name']} ({s['role']}; markets {', '.join(s['markets'])}; status {s.get('status', 'live')})" for s in systems]
    return {"ref": "INV-ALL", "doc_id": None, "title": "AI inventory", "text": "\n".join(lines)}


# ── documents ───────────────────────────────────────────────────────────────
DOC_TYPES = {"policy": "Policy", "procedure": "Procedure or standard", "dpia": "DPIA or impact assessment",
             "model_card": "Model card or system documentation", "contract": "Contract or vendor terms", "other": "Other"}
MAX_UPLOAD = 10 * 1024 * 1024
PASSAGE_CHARS = 1200


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def extract_text(filename: str, data: bytes) -> str:
    """Plain text from a Markdown, text, Word (.docx) or PDF file. Headings become Markdown headings so passages keep their section."""
    name = filename.lower()
    if name.endswith((".md", ".markdown", ".txt")):
        for enc in ("utf-8-sig", "cp1252"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
        raise ValueError("The text file is not UTF-8 or Windows-1252 encoded.")
    if name.endswith(".docx"):
        import docx  # python-docx
        d = docx.Document(io.BytesIO(data))
        out = []
        for p in d.paragraphs:
            t = p.text.strip()
            if not t:
                out.append("")
                continue
            style = (p.style.name or "").lower() if p.style is not None else ""
            m = re.match(r"heading (\d)", style)
            out.append(f"{'#' * int(m.group(1))} {t}" if m else ("# " + t if style == "title" else t))
        for table in d.tables:
            out.append("\n".join(" | ".join(c.text.strip() for c in row.cells) for row in table.rows))
        return "\n\n".join(p for p in out if p)     # one block per paragraph, so passages break at headings
    if name.endswith(".pdf"):
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        text = "\n\n".join((page.extract_text() or "") for page in reader.pages)
        if len(text.strip()) < 50:
            raise ValueError("No text found in the PDF. A scanned PDF needs OCR first.")
        return text
    raise ValueError("Upload a .docx, .pdf, .md or .txt file.")


def split_passages(doc_id: int, title: str, text: str) -> list[dict]:
    """Splits a document into passages of up to ~1,200 characters, breaking at headings and paragraphs.
    The passage text is copied from the document unchanged, so a quote from it can be checked word for word."""
    text = re.sub(r"\n(#{1,6} )", r"\n\n\1", text.replace("\r\n", "\n"))     # a heading always starts a new block
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    passages, current, section = [], [], ""

    def flush():
        if current:
            passages.append({"ref": f"D{doc_id}.{len(passages) + 1}", "doc_id": doc_id, "title": title,
                             "section": section, "text": "\n\n".join(current)})
            current.clear()

    for block in blocks:
        heading = re.match(r"^#{1,6}\s+(.+)", block.splitlines()[0])
        if heading:
            flush()
            section = heading.group(1).strip()
        if current and sum(len(c) for c in current) + len(block) > PASSAGE_CHARS:
            flush()
        while len(block) > PASSAGE_CHARS * 2:          # a very long paragraph: split at a sentence end
            cut = block.rfind(". ", 0, PASSAGE_CHARS) + 1 or PASSAGE_CHARS
            current.append(block[:cut].strip())
            flush()
            block = block[cut:].strip()
        current.append(block)
    flush()
    return passages


# ── requirement packs ───────────────────────────────────────────────────────
def load_packs(folder: Path = PACKS) -> list[dict]:
    index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
    packs = []
    for entry in index:
        pack = json.loads((folder / entry["file"]).read_text(encoding="utf-8"))
        pack["voluntary"] = bool(entry.get("voluntary"))
        for r in pack["requirements"]:
            r.setdefault("parameters", {})
            r.setdefault("severity", "law")
        packs.append(pack)
    return packs


def pack_rows(pack: dict) -> list[dict]:
    """Rows for reg.requirements."""
    return [{"req_id": r["id"], "pack": pack["id"], "jurisdiction": pack["jurisdiction"], "framework": pack["framework"],
             "ref": r.get("ref", ""), "title": r["title"], "requirement": r["requirement"], "evidence": r.get("evidence", ""),
             "scope": r["scope"], "applies_if": r.get("applies_if", {}), "effective_from": r.get("effective_from"),
             "theme": r["theme"], "severity": r.get("severity", "law"), "parameters": r.get("parameters", {}),
             "keywords": r.get("keywords", []), "source_url": pack.get("source_url", ""), "pack_status": pack.get("status", "needs_review")}
            for r in pack["requirements"]]


# ── applicability ───────────────────────────────────────────────────────────
INTL = "INTL"       # voluntary international standards (ISO/IEC 42001, NIST AI RMF): apply in every market once imported

def _check(cond: dict, system: dict) -> tuple[bool, list[str]]:
    """Whether a system meets a requirement's conditions, and the reasons in words."""
    reasons = []
    for key, want in cond.items():
        if key == "role":
            ok = system["role"] == "both" or system["role"] in want
            reasons.append(f"role: {system['role']}")
        elif key == "high_risk":
            ref = USE_CATEGORIES.get(system["use_category"], USE_CATEGORIES["other"])[1]
            ok = (ref is not None) == want
            reasons.append(f"high-risk ({ref})" if ref else "not high-risk")
        elif key == "use_category":
            ok = system["use_category"] in want
            reasons.append(f"use: {USE_CATEGORIES[system['use_category']][0].lower()}")
        elif key == "any_of":
            results = [_check(c, system) for c in want]
            ok = any(r[0] for r in results)
            reasons.append(" or ".join(r for res in results if res[0] for r in res[1]) if ok else "none of the triggers")
        elif key in FLAGS:
            ok = bool(system.get(key)) == want
            reasons.append(FLAG_LABELS[key] if system.get(key) else NOT_FLAG_LABELS[key])
        elif key == "any_system":
            continue                                    # organisation-level only
        else:
            raise ValueError(f"unknown condition {key}")
        if not ok:
            return False, reasons
    return True, reasons


def _date(v) -> dt.date | None:
    if v in (None, ""):
        return None
    return v if isinstance(v, dt.date) else dt.date.fromisoformat(str(v))


def applicability(requirements: list[dict], systems: list[dict], profile_markets: list[str], as_of: dt.date) -> list[dict]:
    """For every requirement, decides whether it applies to the organisation or to each AI system, with the reason.

    Jurisdiction follows where a system is used, not where the company is based: a system's requirements come from the
    markets in its inventory entry. Organisation-level requirements apply in every market the company operates in.
    Returns rows {req_id, system_code, status: applies | upcoming | not_applicable, reason}. Retired systems are left out.
    """
    live = [s for s in systems if s.get("status", "live") != "retired"]
    company_markets = set(profile_markets) | {m for s in live for m in s["markets"]}
    rows = []
    for r in requirements:
        j, cond, start = r["jurisdiction"], r.get("applies_if") or {}, _date(r.get("effective_from"))
        in_force = start is None or start <= as_of
        timing = f"in force since {start.isoformat()}" if start and in_force else ("in force" if in_force else f"applies from {start.isoformat()}")
        status_if_applies = "applies" if in_force else "upcoming"
        intl = j == INTL
        if r["scope"] == "organisation":
            if not (company_markets if intl else j in company_markets):
                continue
            why = ["voluntary standard you chose, applied in every market"] if intl else [f"the company operates in {j}"]
            if "any_system" in cond:
                hits = [s["code"] for s in live if (intl or j in s["markets"]) and _check(cond["any_system"], s)[0]]
                if not hits:
                    rows.append({"req_id": r["req_id"], "system_code": None, "status": "not_applicable",
                                 "reason": f"No AI system {'' if intl else f'in {j} '}meets the trigger ({', '.join(cond['any_system'])})"})
                    continue
                why.append(f"triggered by {', '.join(hits)}")
            rows.append({"req_id": r["req_id"], "system_code": None, "status": status_if_applies, "reason": "; ".join(why + [timing])})
            continue
        for s in live:
            if not intl and j not in s["markets"]:
                continue
            where = "voluntary standard you chose" if intl else f"used in {j}"
            ok, reasons = _check(cond, s)
            if ok:
                rows.append({"req_id": r["req_id"], "system_code": s["code"], "status": status_if_applies,
                             "reason": "; ".join([where, *reasons, timing])})
            else:
                note = USE_CATEGORIES.get(s["use_category"], USE_CATEGORIES["other"])[2] if "high_risk" in cond else ""
                rows.append({"req_id": r["req_id"], "system_code": s["code"], "status": "not_applicable",
                             "reason": "; ".join([where, *reasons]) + (f". {note}" if note else "")})
    return rows


def uncovered_markets(packs: list[dict], systems: list[dict], profile_markets: list[str]) -> list[str]:
    """Markets the company or its systems operate in that no imported pack covers: their laws are not assessed."""
    covered = {p["jurisdiction"] for p in packs}          # INTL packs are voluntary and cover no market's law
    used = set(profile_markets) | {m for s in systems if s.get("status", "live") != "retired" for m in s["markets"]}
    return sorted(used - covered)


# ── batches: what each model call assesses ──────────────────────────────────
BATCH_SIZE = 6
SEND_ALL_CHARS = 40000      # a small set of documents goes to every call in full
PASSAGE_BUDGET = 24000      # otherwise, the best-matching passages up to this size


def _score(passage: dict, words: set[str]) -> int:
    t = passage["text"].lower()
    return sum(t.count(w) for w in words)


def select_passages(doc_passages: list[dict], reqs: list[dict], system: dict | None, linked_doc_ids: set[int]) -> list[dict]:
    """The passages one call may quote: everything when the documents are small; otherwise the passages that best match the
    requirements' keywords, with documents linked to the system first. The inventory entry is always included."""
    fixed = [inventory_passage(system)] if system else []
    total = sum(len(p["text"]) for p in doc_passages)
    if total <= SEND_ALL_CHARS:
        chosen = list(doc_passages)
    else:
        words = {k.lower() for r in reqs for k in r.get("keywords", [])}
        words |= {w for r in reqs for w in re.findall(r"[a-z]{5,}", r["title"].lower())}
        if system:
            words |= {system["code"].lower(), system["name"].lower()}
        ranked = sorted(doc_passages, key=lambda p: (p["doc_id"] not in linked_doc_ids, -_score(p, words)))
        chosen, size = [], 0
        for p in ranked:
            if p["doc_id"] not in linked_doc_ids and _score(p, words) == 0:
                continue
            if size + len(p["text"]) > PASSAGE_BUDGET:
                continue
            chosen.append(p)
            size += len(p["text"])
        chosen.sort(key=lambda p: (p["doc_id"], int(p["ref"].split(".")[1])))
    return fixed + chosen


def subject(system: dict | None, profile: dict) -> dict:
    if system is None:
        return {"type": "organisation", "name": profile["name"], "description": profile["description"],
                "markets": profile["markets"]}
    cat, ref, _ = USE_CATEGORIES.get(system["use_category"], USE_CATEGORIES["other"])
    return {"type": "system", "code": system["code"], "name": system["name"], "purpose": system.get("purpose", ""),
            "role": system["role"], "use": cat, "eu_ai_act_risk": f"high-risk ({ref})" if ref else "not high-risk",
            "markets": system["markets"], "affected_people": system.get("affected_people", ""),
            "characteristics": [FLAG_LABELS[f] for f in FLAGS if system.get(f)]}


def build_batches(applicable: list[dict], requirements: dict[str, dict], systems: dict[str, dict], documents: list[dict],
                  profile: dict) -> list[dict]:
    """Groups the applicable items into model calls: per subject (organisation or system), up to BATCH_SIZE requirements,
    ordered by theme so related requirements are assessed together."""
    doc_passages = [p for d in documents for p in split_passages(d["doc_id"], d["title"], d["text"])]
    inventory_all = inventory_summary_passage(list(systems.values())) if systems else None
    by_subject: dict[str | None, list[dict]] = {}
    for a in applicable:
        by_subject.setdefault(a["system_code"], []).append(a)
    batches = []
    for code in sorted(by_subject, key=lambda c: (c is not None, c or "")):
        items = sorted(by_subject[code], key=lambda a: (requirements[a["req_id"]]["theme"], a["req_id"]))
        system = systems.get(code) if code else None
        linked = {d["doc_id"] for d in documents if system and d.get("system_id") == system.get("system_id")}
        for i in range(0, len(items), BATCH_SIZE):
            chunk = items[i:i + BATCH_SIZE]
            reqs = [requirements[a["req_id"]] for a in chunk]
            passages = select_passages(doc_passages, reqs, system, linked)
            if system is None and inventory_all:
                passages = [inventory_all] + passages
            batches.append({"system_code": code, "subject": subject(system, profile), "items": chunk,
                            "req_ids": [a["req_id"] for a in chunk],
                            "passages": [{k: p[k] for k in ("ref", "doc_id", "title", "text")} for p in passages]})
    return batches


# ── the gap register ────────────────────────────────────────────────────────
RATINGS = {"met": "Met", "partial": "Partly met", "gap": "Gap", "no_evidence": "No evidence"}
OPEN_RATINGS = ("gap", "no_evidence", "partial")
THEMES = {
    "ai-literacy": "AI literacy and training", "prohibited-practices": "Prohibited AI practices",
    "risk-classification": "Risk classification of AI systems", "ai-risk-management": "AI risk management",
    "data-quality": "Training data quality and bias", "documentation-logging": "Technical documentation and logs",
    "human-oversight": "Human oversight and review of automated decisions", "ai-governance": "AI quality management",
    "registration": "Registration, licensing and conformity", "incident-reporting": "AI incident reporting",
    "ai-monitoring": "Monitoring AI systems in use", "transparency-notice": "Telling people about AI and data use",
    "impact-assessment": "Impact assessments (DPIA, fundamental rights)", "explanation": "Explaining decisions",
    "content-labelling": "Labelling AI-generated content", "records": "Records of processing",
    "governance-roles": "Accountable roles (DPO, Information Officer)", "breach-notification": "Breach notification",
    "data-subject-rights": "Data subject rights", "vendors": "Vendors and processors", "cross-border": "Cross-border transfers",
    "retention": "Retention", "security": "Security", "lawful-basis": "Lawful basis", "special-category": "Special category and biometric data",
}


def priority(item: dict, req: dict, system: dict | None) -> tuple[str | None, int]:
    """High, medium or low for an open gap; None for a requirement that is met or not yet rated."""
    rating = item.get("rating")
    if rating not in OPEN_RATINGS:
        return None, 0
    score = {"gap": 3, "no_evidence": 3, "partial": 2}[rating]
    score += 2 if req.get("severity", "law") == "law" else 0
    if system:
        score += 2 if is_high_risk(system) else 0
        score += 1 if system.get("special_category_data") else 0
        score += 1 if system.get("automated_decisions") else 0
    else:
        score += 1                                       # organisation-wide gaps affect every system
    return ("high" if score >= 7 else "medium" if score >= 5 else "low"), score


def crosswalk(items: list[dict], requirements: dict[str, dict]) -> list[dict]:
    """Groups open gaps by theme, so one action can close gaps across frameworks and markets. Where markets set different
    deadlines for the same thing, the strictest is named so one procedure meets all of them."""
    groups: dict[str, dict] = {}
    for it in items:
        if it.get("rating") not in OPEN_RATINGS or it.get("decision") == "dismissed":
            continue
        r = requirements[it["req_id"]]
        g = groups.setdefault(r["theme"], {"theme": r["theme"], "label": THEMES.get(r["theme"], r["theme"]), "items": [],
                                           "frameworks": set(), "subjects": set(), "deadlines": {}})
        g["items"].append(it)
        g["frameworks"].add(r["framework"].split(" (")[0])
        g["subjects"].add(it["subject_label"])
    for r in requirements.values():           # deadlines from every applicable requirement in the theme, gap or not
        g = groups.get(r["theme"])
        if g is None:
            continue
        for key, unit in (("deadline_hours", "hours"), ("deadline_days", "days")):
            if key in (r.get("parameters") or {}) and any(i["req_id"] == r["req_id"] for i in items):
                g["deadlines"].setdefault(unit, {})[r["jurisdiction"]] = r["parameters"][key]
    out = []
    for g in groups.values():
        notes = []
        for unit, per in g["deadlines"].items():
            if len(set(per.values())) > 1:
                strictest = min(per.values())
                listing = " · ".join(f"{j} {v} {unit}" for j, v in sorted(per.items(), key=lambda kv: kv[1]))
                notes.append(f"Deadlines differ ({listing}): a single procedure must meet the strictest, {strictest} {unit}.")
        out.append({**g, "frameworks": sorted(g["frameworks"]), "subjects": sorted(g["subjects"]), "notes": notes,
                    "count": len(g["items"])})
    return sorted(out, key=lambda g: (-g["count"], g["label"]))


# ── staying current: which requirements an approved law change touches ──────
MATCH_THRESHOLD = 4


def brief_text(title: str, brief: dict) -> str:
    parts = [title, brief.get("summary", ""), brief.get("what_changed", "")]
    parts += [o.get("text", "") for o in brief.get("obligations", [])]
    return " ".join(p for p in parts if p).lower()


def affected_requirements(jurisdiction: str, title: str, brief: dict, requirements: list[dict]) -> list[dict]:
    """The requirements in the same market that an approved change is about, by the requirements' keywords found in the
    brief. A phrase counts double, a single word once; a requirement needs MATCH_THRESHOLD points, so a brief that only says
    "inform" or "notice" in passing does not reopen unrelated requirements. Returns [{req_id, words}], best match first."""
    text = brief_text(title, brief or {})
    out = []
    for r in requirements:
        if r["jurisdiction"] != jurisdiction:
            continue
        words = [k for k in r.get("keywords") or [] if re.search(r"\b" + re.escape(k.lower()), text)]
        score = sum(2 if (" " in k or "-" in k) else 1 for k in words)
        if score >= MATCH_THRESHOLD:
            out.append({"req_id": r["req_id"], "words": words, "score": score})
    return sorted(out, key=lambda m: -m["score"])
