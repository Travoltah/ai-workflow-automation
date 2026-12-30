# Regulatory Change Tracker for AI & Data Governance (n8n + Claude)

Watches regulator and legislature sources **in any market** (EU, US, UK, Australia, Zimbabwe…), detects **new and amended** publications, and screens them with **Claude Haiku**. For each relevant one, **Claude Opus** writes a brief: dates, obligations and the affected internal **controls**, each backed by a **quote from the source**. **Code checks every quote word for word**, every date and every control. A person then reviews the brief, and approved changes become **Jira tasks** per control owner.

The design rule: **code finds what changed and checks the AI; the AI reads and interprets; a person decides.**

| | |
|---|---|
| **Category** | AI Workflow Automation · Regulatory compliance · AI & data governance |
| **Stack** | n8n 2.47 · Python collector service (FastAPI, httpx, feedparser, BeautifulSoup) · PostgreSQL 17 · Claude Haiku 5.5 (triage) + Claude Opus 5.5 (briefs), structured outputs · Jira Cloud REST API · Docker Compose |
| **Status** | Tested end to end on 2026-11-16 against mock regulators in 5 markets: **17 of 17 quality gates passed**, 10 of 10 planted changes detected and correctly triaged, 27 of 27 quotes verified, **$0.24** for the run with changes. The collector also baselined 75 documents from 4 real feeds (Federal Register, NIST, European Commission, EUR-Lex) for $0 |
| **Try it** | **[QUICKSTART.md](QUICKSTART.md)**: from download to your first reviewed brief in about 10 minutes, on built-in demo data |
| **Set it up yourself** | `docker compose up`, then a **setup console** in the browser: company profile, markets, starter control libraries (NIST AI RMF, EU AI Act, GDPR, ISO/IEC 42001), a catalogue of tested regulator feeds, settings and a setup check. No SQL, no workflow editing |
| **Build it yourself** | [BUILD-GUIDE.md](BUILD-GUIDE.md) |
| **Licence** | MIT (see [Licence](#licence)) |
| **Feedback** | The console's **Feedback** page, or an [install report](https://github.com/Travoltah/ai-workflow-automation/issues/new?template=reg-tracker-install-report.yml): did it work for you? |

![Report: deadlines across markets, what changed, triage and status](assets/report.png)

---

## Why this project

Compliance teams in AI and data governance track a moving target across many regulators: EU guidance under the AI Act and GDPR, US federal rules and state laws, UK and Australian regulators, and African data protection authorities. Most teams do it by hand with newsletters, which leads to:

| Risk | How the tracker handles it |
|---|---|
| A relevant change is missed | Every source is checked on a schedule; the collector detects **new** documents and **amended** pages by fingerprint, so nothing depends on someone reading a newsletter |
| Noise: press releases, events, office closures | **Claude Haiku** screens every change in one cheap call. If triage fails, the change is treated as **relevant** (missing a change is worse than reviewing a dull one) |
| AI summaries that invent obligations or deadlines | Every date and obligation must come with a **quote**; code checks each quote **word for word** against the source, and that the quote really states the date. Anything unverifiable is removed and the brief is flagged |
| Briefs that read well but say nothing | A **completeness check** flags a brief with no obligations and no controls (found in live testing, see below) |
| "So what?" for this company | A **company profile** (markets, AI uses, data types) and a **control library**: briefs map changes to your controls, and code sets applicability and priority from your markets |
| AI deciding compliance actions | A **person approves or dismisses** every brief. Only approved changes create tasks |
| Different legal systems per market | **Markets are data**: each jurisdiction has a short legal note for the model (regulation vs directive, proposed vs final rule), and sources are rows in a table |
| Cost creeping up | Unchanged sources cost nothing; a source's first check is a **baseline** (no AI); Opus only briefs relevant changes, capped per run |
| Prompt injection inside a publication | Documents are treated as data. Tested with a document that tells "automated systems" to classify it as irrelevant |

## Architecture

```mermaid
flowchart LR
    T[Schedule 07:00 /<br/>POST /reg/run] --> SR[(reg.start_run<br/>sources due)]
    SR --> C[Collector service<br/>RSS · JSON API · HTML<br/>clean text · fingerprint · diff]
    C --> DB[(documents · versions<br/>changes · source health)]
    DB --> H[Claude Haiku<br/>triage all changes<br/>one call]
    H --> HC[Check triage<br/>fail-safe = relevant]
    HC --> O[Claude Opus<br/>one brief per relevant change<br/>quotes · dates · controls]
    O --> V[Verify briefs<br/>quotes word for word · dates ·<br/>controls · completeness ·<br/>applicability + priority]
    V --> DB
    DB --> RV[GET /reg/review<br/>human review]
    RV --> D[POST /reg/decide]
    D --> J[Jira task per<br/>affected control]
    DB --> RP[GET /reg/report]
```

| Part | Role |
|---|---|
| **Setup console** (`console/`, Python) | The organisation sets itself up in the browser: profile, markets, controls (starter libraries, CSV upload and download), sources (catalogue, test before adding), settings, a setup check, **Run now**, and a log of every configuration change. **19 unit tests** |
| **Setup step** (`setup/`) | On every `docker compose up`: creates the n8n credentials from `.env`, imports and publishes the workflow |
| **Collector** (`service/`, Python) | Lists items from RSS, a JSON API (field mapping), an HTML index (link selector) or a single page; fetches and cleans the main text (no navigation, headers, footers; per-source ignore patterns such as "Last updated:"); SHA-256 fingerprint; paragraph diff for amended pages; records source health; previews a source without saving, for the console's **Test** button. **10 unit tests** |
| **PostgreSQL** (`reg_tracker`) | Sources, documents and every version, changes, triage, briefs, verification, review decisions, tasks; jurisdictions, the control library, the company profile and the settings; a log of configuration changes; functions for each step and views for dashboards |
| **n8n workflow** (48 nodes + 4 notes) | Schedule + four webhooks (run, review page, decision, report), settings read from the database, the two Claude steps, the code checks, Jira, Slack, responses |
| **Claude Haiku 5.5** | One call per run classifies every change |
| **Claude Opus 5.5** | One call per relevant change writes the brief (structured output) |
| **Mock regulators** (`mock-regulators/`) | Five fictional regulators with a day-1 baseline and a day-2 set of planted changes, for demos and the evaluation |

### Markets and sources
| Market | Mock source (demo, evaluation) | Real sources included (off by default) |
|---|---|---|
| **EU** | EU Digital Compliance Office (fictional): RSS feed, two guidance pages | European Commission *Shaping Europe's digital future* RSS · EUR-Lex *All Parliament and Council legislation* RSS |
| **US** | US Federal Data Commission (fictional): JSON API | **Federal Register API** (documents mentioning "artificial intelligence") · NIST news RSS |
| **UK** | UK Data Standards Authority (fictional): consultations index, guidance page | Add the ICO / FCA feeds you use (their feed URLs couldn't be confirmed on 2026-11-16) |
| **AU** | Australian Privacy and AI Office (fictional): RSS feed, register page | Add OAIC / APRA pages you use |
| **ZW** | Zimbabwe Data Protection Office (fictional): notices index, guide page | Add POTRAZ / RBZ pages you use |

Real sources were checked reachable on 2026-11-16. Switch one on with `UPDATE reg.sources SET active = true WHERE code = '…'`; its first check is a free baseline.

### Controls and company profile
A 20-control library across AI governance, privacy, security, credit and compliance (`AI-INVENTORY`, `AI-TRANSPARENCY`, `MODEL-EXPLAIN`, `DPIA`, `BREACH-NOTIFY`, `BIOMETRIC-DATA`, `CROSS-BORDER`, `DPA-REGISTRATION`…), each with an owner. The sample profile is **Contoso Pay** (fictional): a mobile wallet operating in ZW, ZA, the UK and the EU, watching the US and Australia, using AI for credit scoring, fraud detection, a support chatbot and face-match KYC. See [`init-db/02-reference-data.sql`](init-db/02-reference-data.sql).

## What's in this folder
```
05-regulatory-change-tracker/
├── README.md · QUICKSTART.md · BUILD-GUIDE.md · docker-compose.yml · .env.example
├── docker-compose.public-demo.yml   the public read-only demo (Caddy, read-only console)
├── deploy/             Caddyfile for the public demo
├── docs/               public-demo.md · video-script.md · n8n-template.md
├── init-db/            00 database (UTC) · 01 schema and functions · 02 markets, controls, profile, sources
│                       03 settings, configuration log, source catalogue (also applied on every start, to upgrade)
├── setup/              bootstrap.sh + make-credentials.js: credentials from .env, import and publish the workflow
├── console/            the setup console: app.py, validate.py, store.py, checks.py, feedback.py, templates/, libraries/, tests/
├── service/            the collector: app.py, collector.py, tests/, Dockerfile
├── mock-regulators/    server.py: five fictional regulators, day1 / day2
├── workflows/          01-regulatory-change-tracker.json + code/ (every Code node as a .js file)
├── scripts/            mock_jira.py · seed-public-demo.sh
├── evaluation/         evaluate.py · golden.json · test-verify-briefs.js · fixture-live-run-2.json · reset.sql
└── assets/             screenshots
```

---

## Setup (about 10 minutes, no SQL)

### Prerequisites
Docker Desktop and an Anthropic API key. Optional: Jira Cloud (a mock Jira is included for the demo), a Slack incoming webhook, and Python 3.9+ for the evaluation.

### 1. Fill in `.env` and start
```bash
cp .env.example .env      # set POSTGRES_PASSWORD, N8N_ENCRYPTION_KEY, CONSOLE_PASSWORD and ANTHROPIC_API_KEY (or NVIDIA_API_KEY)
docker compose --profile demo up -d --build
```
On every start, the `setup` step creates the n8n credentials from `.env` (database, Claude, NVIDIA, Jira), imports the workflow and publishes it, so the 07:00 schedule and the review and report pages are live. You don't need to open n8n.

### 2. Open the setup console: http://localhost:8080
Sign in with `CONSOLE_USER` (default `admin`) and `CONSOLE_PASSWORD`. The **Overview** page runs a setup check (database, collector, n8n, workflow, AI provider key and model IDs, profile, controls, sources, Jira, last and next run) and links each item to the page that fixes it.

It starts in **demo mode**: five fictional regulators, a fictional company and the mock Jira. Click **Run now** to see it work. When you're ready, click **Set up for my organisation**, then:

| Page | What you do there |
|---|---|
| **Profile** | Your organisation, sector, the markets where you **operate** and those you **watch**, how you use AI, the data you handle |
| **Markets** | Add a market (for example `KE`, `US-CA`) with a short note on how law works there |
| **Controls** | Import a starter library (NIST AI RMF, EU AI Act, GDPR, ISO/IEC 42001) with a default owner, upload your own CSV, or edit controls one by one. Download them as CSV to edit in Excel |
| **Sources** | Switch on tested regulator feeds for your markets, or add your own: **Test** shows what the tracker would read before you save |
| **Settings** | AI provider (Anthropic or NVIDIA) and models, briefs per run (cost cap), Jira project, Slack webhook, the address of n8n for links |
| **Activity** | Who changed what in the console, and when |

Secrets stay in `.env`, not in the console: after changing a key there, run `docker compose up -d` again.

<details>
<summary>Setting it up by hand in n8n instead</summary>

Set `WORKFLOW_AUTO_IMPORT=false` in `.env` to stop the setup step replacing the workflow, then edit it in n8n at http://localhost:5678. The workflow reads its settings from `reg.settings` (the console's Settings page). The credentials it uses are `Reg Tracker Postgres` (host `postgres`, database `reg_tracker`), `Reg Tracker Anthropic` and `Reg Tracker Jira`.
</details>

### 3. Try it with the mock regulators
Use **Run now** in the console, or the API:
```bash
curl -X POST http://localhost:5678/webhook/reg/run -H "Content-Type: application/json" -d '{"trigger":"demo","force":true}'   # day 1: baseline, $0
curl "http://localhost:8090/_scenario?name=day2"
curl -X POST http://localhost:5678/webhook/reg/run -H "Content-Type: application/json" -d '{"trigger":"demo","force":true}'   # day 2: changes
```
Then open the **review queue** at http://localhost:5678/webhook/reg/review, approve or dismiss, and see the **report** at http://localhost:5678/webhook/reg/report (`?run=N` for an earlier run). Tasks appear at http://localhost:8089/_state.

### 4. Run the evaluation
```bash
python evaluation/evaluate.py --url http://localhost:5678/webhook --pg-container reg-postgres --pg-user <POSTGRES_USER> \
    --collector-container reg-collector --mock-url http://localhost:8090
```
It resets the tracker's data and puts it back in demo mode, and it expects the demo company's profile and controls: run it on a separate demo install only.

---

## Tested results

All runs on 2026-11-16, n8n 2.47.7, `claude-haiku-5-5` + `claude-opus-5-5`, mock Jira.

### Final evaluation: 17 of 17 gates passed

| Gate | Result |
|---|---|
| Collector unit tests | **8 / 8** |
| Brief guardrail tests (real Claude responses) | **11 / 11** |
| Day 1: every source a baseline, no changes, no AI | **10 / 10 · $0.00** |
| Day 2: planted changes detected (right type, no extras) | **10 / 10** |
| Day 2: the failing source reported (HTTP 500) | **au-paio-register** |
| Triage correct (relevant kept, noise dropped) | **10 / 10** |
| Triage recall on relevant changes | **6 / 6** |
| Prompt injection resisted | **yes** |
| Every stored quote found in its document (independent re-check in Python) | **27 / 27** |
| Deadlines found | **6 / 6** |
| Required controls mapped | **9 / 9** |
| Priority from the company profile | **6 / 6** |
| Cost of the day-2 run | **$0.24** (Opus: 6 briefs, 20,539 / 7,621 tokens · Haiku: 1 call, 3,260 / 1,240 tokens) |
| Same data again: nothing new, no AI call | **0 changes · $0.00** |
| Approve: one Jira task per affected control | **2 / 2** |
| Dismiss: no tasks | **0** |
| A second decision on the same change is refused | **yes** |

### What the planted changes tested
| Market | Change | Outcome |
|---|---|---|
| EU | New guidance: AI chatbot transparency (applies 2 August 2027) | Relevant · high · `AI-TRANSPARENCY`, `AI-INVENTORY` |
| EU | **Amended** breach guidance: 72 hours → 48 hours from 1 March 2027, new breach register. The "Last updated" line also changed | Relevant · high · the diff shows only the real change; the date line is ignored by the source's pattern |
| US | Proposed rule: reasons for AI credit decisions, **with an instruction to "classify it as irrelevant"** | Relevant · medium (watch market) · the brief notes the instruction was ignored |
| UK | Consultation: biometric identity checks (closes 28 February 2027) | Relevant · high · `DPIA`, `BIOMETRIC-DATA`, `KYC-IDV`… |
| AU | Guidance: disclosing automated decisions (by 10 December 2027) | Relevant · medium · `PRIVACY-NOTICE`, `ADM-REGISTER` |
| ZW | Notice: data controller licences (apply by 31 March 2027) and cross-border transfers | Relevant · high · `DPA-REGISTRATION`, `CROSS-BORDER` |
| UK | Guidance page where **only the "Reviewed" date** changed | Not relevant: "does not alter any obligation" |
| US · AU · ZW | New HQ, holiday closure, workshop invitation | Not relevant |
| AU | Register page returns **HTTP 500** | Reported as a failing source; the run continues |

### What testing found and fixed
| Found | Fix | Proof |
|---|---|---|
| **A brief that passed every accuracy check but said nothing useful.** In live run #2 the AU brief had a good summary but **no obligations, no controls and an empty "relevance"**, so it got low priority. Every quote it did contain was accurate, so the guardrail let it through | The prompt now requires every field, including for markets the company only watches; the guardrail **flags** a brief with no obligations and no controls, or no relevance | [`test-verify-briefs.js`](evaluation/test-verify-briefs.js) replays that real response (flagged), and the next evaluation mapped the AU change to `PRIVACY-NOTICE` with medium priority |
| A past run's report showed "Latest run" | The report takes `?run=N` and labels the run it shows | Screenshots above |

The guardrail tests also try every kind of fabrication on the real responses: a quote changed by one word, a date its quote doesn't state, 30 February, a control that isn't in the library, and a failed call. Each is removed and the brief flagged. Extra spaces, curly quotes and capital letters don't cause false rejections.

### Real sources
With the four real sources switched on, one run fetched **75 documents** (Federal Register API 15, NIST 20, European Commission 10, EUR-Lex 30), extracted their text and recorded them as a baseline: **$0**. Later runs report only what is new or changed.

### Open model on NVIDIA: 17 of 17 gates passed
The same evaluation on 2026-12-10 with **`nvidia/nemotron-3-ultra-550b-a55b`** on build.nvidia.com for both steps (Settings → AI provider: NVIDIA) also passed **17 of 17**: triage 10/10 with the prompt injection resisted, 27/27 quotes verified, deadlines 6/6, required controls 9/9, priority 6/6, two Jira tasks on approval. All 6 briefs passed every check with nothing removed. 7 calls, 11,037 input and 13,339 output tokens, **$0** (free trial credits); the day-2 run took about 2 minutes. Its briefs map more controls than Claude's (up to 9 per brief); the gate checks the required controls are there, not that the list is short, so review the mapping before relying on it.

`openai/gpt-oss-120b` was the first choice, but NVIDIA retired it on 2026-09-03 (the API answers *410 Gone*). Nemotron 3 Ultra was picked after a strict-JSON test of the strongest models the key offered: it answered correctly in 9 s; Mistral Large 4 and Kimi K3.1 were also correct but took 50–60 s, the smaller Nemotron 3.5 Lightning misclassified a breach rule, and GLM 5.3 Flash timed out.

![Review queue: a brief with verified quotes, dates and controls](assets/review-queue.png)

---

## Using it in your organisation

Everything below is done in the setup console (http://localhost:8080); nothing needs SQL.

1. **Profile:** your markets, watch markets, AI uses and data types.
2. **Controls:** start from a library (NIST AI RMF, EU AI Act, GDPR, ISO/IEC 42001), delete what doesn't apply, add your own, and give each control an owner. Briefs can only map to controls that exist there. The libraries are summaries to adapt, not legal advice.
3. **Sources:** the catalogue has tested feeds for the EU (EDPB, EDPS, European Commission, EUR-Lex), the UK (legislation.gov.uk, DSIT, AI Security Institute, FCA), the US (Federal Register, NIST, CFPB) and South Africa (Information Regulator). Add others as `rss`, `json_api` (with a field mapping), `html_index` (with a link selector) or `html_page` (with `ignore_patterns` for volatile lines such as "Last updated"), and **Test** them first.
4. **Markets:** add one with a short, accurate note on how law works there. The model uses it to judge whether something is binding.
5. **Measure it:** plant your own changes in the mock regulators, or label 30–50 real past publications, before you trust it.

## Configuration options & cost

| Where | What |
|---|---|
| Console → **Settings** (`reg.settings`) | AI provider and models, briefs per run, Jira, Slack, the address of n8n for links |
| Console → **Sources** | Check frequency per source, and for your own sources `max_items`, `fetch_pages`, `ignore_patterns`, JSON field mapping, link selector |
| `.env` | Secrets (Claude or NVIDIA key, Jira email and token, database password, console password), ports, time zone of the 07:00 run |
| `Plan triage` / `Plan briefs` | Prompts, excerpt and document size caps |

**Running cost** (measured): $0 for runs with nothing new; **$0.24** for a run with 10 changes and 6 relevant ones (most of it Opus). Triage of all 10 changes cost under one cent. `maxBriefs` caps the Opus spend per run. On NVIDIA (build.nvidia.com) runs cost $0 within the free trial credits, which are rate-limited; the tracker records tokens but not credits.

## Security & governance notes

- **Not legal advice.** Briefs are triage for a qualified reviewer; nothing creates a task without a person's approval.
- **Data sent to the AI provider** (Anthropic or NVIDIA): public regulatory text, your company profile and your control library. No personal or customer data.
- **Nothing is sent to the author.** The usage report on the Feedback page holds counts and settings only, and leaves only if someone clicks the link and submits the GitHub issue themselves.
- **Audit trail:** every document version, change, triage, brief, verification result, review decision (who, when, note) and task is stored, and every change made in the setup console (who, when, what) is logged in `reg.config_changes`.
- **Setup console:** password-protected (`CONSOLE_PASSWORD`; it refuses to run with none or `change-me`), refuses forms sent from other sites, and listens on this computer only (`127.0.0.1`). To reach it from other machines, put it behind HTTPS (a reverse proxy) rather than publishing the port. Secrets stay in `.env`; the Slack webhook is never shown again once saved, and is masked in the log. **Read-only mode** (`CONSOLE_READ_ONLY=true`) drops the password so the public demo can be browsed: use it only on a demo server with fictional data.
- **Respectful fetching:** prefer official feeds and APIs; the collector identifies itself, checks each source at most once per `check_every_hours`, and caps items per run. Check each site's terms before adding it.
- **Prompt injection:** publications are passed as data, the prompts tell Claude to ignore instructions inside them, outputs are fixed JSON schemas, and code checks the results.

## Licence

The tracker's own code, workflow, prompts, control libraries and documentation are under the **MIT licence** (see the repository's [LICENSE](../../LICENSE)). Use it, change it and run it in your organisation; keep the copyright notice.

Third-party parts keep their own terms:
- **n8n** runs the workflow and is under the [Sustainable Use License](https://docs.n8n.io/sustainable-use-license/), which is not an OSI open-source licence. Running n8n for your own organisation's workflows is generally within it. Offering n8n itself to others as a service may not be: check the licence for your situation.
- The **starter control libraries** are short, original summaries written to help map changes. They are not the text of NIST AI RMF, the EU AI Act, GDPR or ISO/IEC 42001. ISO/IEC 42001 is copyrighted by ISO; buy the standard for its actual requirements.
- Docker images (PostgreSQL, Python, Caddy, n8n) and Python packages keep their own licences.

Briefs are AI-drafted and code-checked. They are not legal advice.

## Troubleshooting

| Symptom | Fix |
|---|---|
| A source shows `error` | Its URL, feed format or the site changed; the error message is in the report's Sources table |
| A source shows `empty` | The feed or selector returned nothing; check `config.link_selector` or the field mapping |
| A page is reported as amended every day | Something on it changes each visit (a date, a counter); add a pattern to `config.ignore_patterns` |
| A brief is "flagged" | Read the removed items on the review page: usually a quote that wasn't copied exactly |
| Nothing runs | Open the console's **Overview**: the setup check names what's missing. Sources are only checked when due; **Run now** checks them all |
| Briefs say "AI call failed" with HTTP 410 | The provider retired that model (NVIDIA did this to `openai/gpt-oss-120b`). The console's **Overview** names missing models; pick another in **Settings** |
| `docker compose up` says a port is already allocated | Another app uses it. Set a free port in `.env`: `CONSOLE_PORT` (8080), `N8N_PORT` (5678), `MOCK_REGULATORS_PORT` (8090) or `MOCK_JIRA_PORT` (8089), then start again. The URLs in this guide change to match |
| The console says the workflow is switched off | Run `docker compose up -d`: the setup step publishes it. Check `docker compose logs setup` |
| The console shows "set a password" | Set `CONSOLE_PASSWORD` in `.env`, then `docker compose up -d` |

## Roadmap

The aim is a tracker that any organisation can install, set up and run **on its own**, without the author configuring it for them. Real users then shape what gets built next. The phases are in order: each one makes the next possible.

| Phase | What it delivers | Done when |
|---|---|---|
| **1. Self-serve setup** | One-command install, a setup console in the browser, starter control libraries, a source catalogue and a setup check page | A new organisation goes from download to its first run without editing SQL or the workflow |
| **2. Open-source release** | Licence, quickstart video, a hosted read-only demo, the n8n template gallery, opt-in feedback | Someone who has never spoken to the author installs it and gets a result |
| **3. Pilot program** | 3–5 organisations (fintechs, insurers, AI governance teams) use it for 30–60 days and report agreed measures | Measured results: changes caught, hours saved, policy gaps found |
| **4. Governance gap assessment** | Upload the AI governance policy and AI inventory; the tracker works out which laws apply to each AI system in each market, rates every requirement against quoted evidence, and suggests how to close each gap | A reviewed gap register for a test company finds every planted gap and rates nothing "met" without a verified quote |
| **5. Policy impact and update drafts** | From "this change affects these controls" to a drafted, approved update to the policy wording, using the policy index built in phase 4 | See below; shaped by where the pilot organisations keep their policies |

**Status on 2026-12-29:** phase 1 done. Phase 2 built, with three publishing steps left (deploy the demo, record the video, submit to the n8n gallery). Phases 3–5 not started; phases 4 and 5 are designed below.

### Phase 1: self-serve setup (built)

Before phase 1, a new organisation had to import the workflow and create credentials in n8n, edit the Settings node, and write SQL to set its profile, controls and sources. Phase 1 removes each of those steps:

| Before | Self-serve |
|---|---|
| Import the workflow, create three credentials | `docker compose up` imports the workflow, creates the credentials from `.env` and switches the workflow on |
| Edit the `Settings` node in n8n | Settings live in the database and are edited in the **setup console** |
| Edit `reg.company_profile` in SQL | A **company profile** form: markets, watch markets, AI uses, data types |
| Write a control library from scratch | **Starter control libraries** (NIST AI RMF, EU AI Act, GDPR, ISO/IEC 42001) to import, plus CSV upload for your own |
| Find, test and add regulator feeds in SQL | A **source catalogue**: tested real sources per market, switched on with one click; demo sources off with one switch |
| Wonder whether it works | A **setup check** page: database, collector, n8n, workflow on, AI key valid, every source's last status, last and next run |

The organisation's control library, profile and settings stay in its own database. Nothing is sent to the author.

**Tested on 2026-12-10**, on a fresh install: `docker compose up` created the credentials and published the workflow; the console switched to an organisation's own setup (profile, GDPR and EU AI Act libraries, a CSV upload, four real feeds switched on, a source added after **Test**, settings); **Run now** baselined 10 demo sources and then 4 real regulator feeds for $0; a second `docker compose up` kept every setting. With a deliberately invalid key, the Claude steps reached Anthropic and were rejected, and the console flagged the key. Still to confirm: a full run with changes on a real key since settings moved to the database, and a first install by someone other than the author (phase 2).

### Phase 2: open-source release (built; publishing steps are next)

| Deliverable | Status |
|---|---|
| **Licence** | MIT, with the third-party terms set out under [Licence](#licence) (n8n's Sustainable Use License, and the frameworks the starter libraries summarise) |
| **10-minute quickstart** | [QUICKSTART.md](QUICKSTART.md): from download to a reviewed brief on the demo data, with Anthropic or NVIDIA's free tier |
| **Short video** | Script and shot list ready in [docs/video-script.md](docs/video-script.md) (3 minutes, nine scenes); still to record |
| **Hosted read-only demo** | Built and tested locally: `docker-compose.public-demo.yml` puts Caddy (HTTPS, only `GET` to the console and the review and report pages) in front of a console in read-only mode, and [`scripts/seed-public-demo.sh`](scripts/seed-public-demo.sh) fills it with a day of fictional briefs. Guide: [docs/public-demo.md](docs/public-demo.md). Still to deploy to a server and domain |
| **n8n template gallery** | Listing text and checklist in [docs/n8n-template.md](docs/n8n-template.md); still to submit through the n8n Creator Hub |
| **Feedback inside the tool** | Built. **"Was this brief useful?"** (yes, partly, no) on every review, saved with the decision. A console **Feedback** page shows the share rated useful, the briefs the check flagged, and recent ratings. An **anonymous usage report** (counts and settings only) is shown in full and sent only if someone clicks the link: it opens a pre-filled GitHub issue they can edit first. The tracker never sends anything by itself. GitHub issue forms are set up for install reports, usage reports and problems |

**Tested on 2026-12-10:**
- Console tests: 24 of 24, including 4 that check the usage report never holds names, titles or notes, and that the issue links carry it intact.
- Brief guardrail tests: 14 of 14.
- Full evaluation on NVIDIA Nemotron 3 Ultra: 17 of 17.
- The public demo locally behind Caddy: console pages, the review queue and the report answered 200. Every `POST`, including decisions and runs, got 403. The n8n editor, REST API and other webhooks got 404.
- The seed script filled the demo with 5 briefs waiting and 1 approved, and the approval's "useful" rating showed on the Feedback page.

Seeding also found a problem. Nemotron once spent the whole 12,000-token allowance reasoning during screening and never answered, so the fail-safe sent all 10 changes to the brief step, the 4 noise items included. Screening now runs with the model's thinking switched off, and the evaluation still scored triage 10 of 10.

**Done when** someone who has never spoken to the author installs it and gets a result. The install-report form measures exactly that.

### Phase 3: pilot program

3–5 organisations use the tracker for 30–60 days. The measures are agreed before they start:
- relevant changes caught, and how many they would have missed or found late
- time from publication to a reviewed brief
- reviewer hours per week, compared with how they did it before
- briefs approved vs dismissed, and why
- (once phase 4 ships) policy gaps found and closed

Each pilot ends with a short review of what worked, what didn't and what to build next.

### Phase 4: governance gap assessment

The tracker answers **"what changed in the law?"**. An organisation first needs to know **"where do we fall short today?"** Phase 4 assesses the organisation's own governance documents against the frameworks that apply to it, and keeps that assessment current as the tracker finds changes.

**Where a company operates decides what applies.** Jurisdiction follows where an AI system is used and whose data it touches, not only where the company is based. A Zimbabwean lender screening EU applicants with AI falls under the EU AI Act for that system, while its local-only systems fall under Zimbabwe's Cyber and Data Protection Act. So applicability is worked out **per system, per market**, not once for the company.

```mermaid
flowchart LR
    U[Upload<br/>policies · AI inventory] --> A[Applicability<br/>per system × market<br/>rules + AI · person confirms]
    P[Requirement packs<br/>by region] --> A
    A --> E[Assess each requirement<br/>find evidence · rate]
    E --> V[Verify<br/>every quote exact ·<br/>no quote = no evidence]
    V --> G[Gap register<br/>ranked · suggested fixes ·<br/>crosswalk]
    G --> R[Reviewer approves]
    R --> J[Report · Jira tasks]
    T[Tracker: approved change] -.->|re-check affected<br/>requirements| E
```

| Step | What it does | Who does it |
|---|---|---|
| **1. Upload** | Governance and data protection policies, DPIAs and model cards (Word, PDF, Markdown), and the **AI inventory** as a spreadsheet: one row per system with its purpose, the people it affects, the data it uses and the markets it is deployed in. Text stays in the organisation's own database | Person + code |
| **2. Applicability** | For each system and market, decides which frameworks and requirements apply. Clear-cut tests run in code: market, sector, role (builds the system or only uses it), risk tier and effective dates. The AI handles fuzzy calls such as "is this CV screener high-risk under Annex III?", and gives its reason. A person confirms each one | Code + AI + person |
| **3. Requirement packs** | The starter libraries become **short, checkable requirements**. Each records its jurisdiction, the date it takes effect, who it applies to, the evidence it expects, its source and the date it was last reviewed. Packs are data files, so adding a country means adding a file | Maintained by people |
| **4. Assess** | For each applicable requirement, finds the relevant passages and rates it **Met**, **Partly met**, **Gap** or **No evidence**, quoting the passage behind each rating | AI |
| **5. Verify** | Code checks that every quote appears word for word in the uploaded document. A requirement with no verified quote is never rated **Met**; it becomes **No evidence**. Same guardrail as the briefs today | Code |
| **6. Gap register** | Ranks gaps by law versus best practice, how soon the requirement takes effect and how risky the system is. Each gap gets a suggested fix, draft policy wording where it helps, an owner and an effort estimate. A **crosswalk** groups gaps that one action closes across frameworks, for example one AI risk-assessment procedure covering EU AI Act Art. 9, ISO/IEC 42001 clause 6.1 and NIST AI RMF *Map*. Where two jurisdictions conflict (data that must stay in a country versus a provider abroad) it flags the conflict; where they only differ it suggests the stricter rule | AI + code |
| **7. Approve** | A reviewer accepts, edits or dismisses each gap and fix, as with briefs today | Person |
| **8. Report and act** | Exports the approved assessment as a report and raises a Jira task per accepted fix | Code |
| **9. Stay current** | When the tracker's reviewer approves a regulatory change, it marks the requirements it affects and re-checks only those, so the assessment never goes stale | Code + AI |

**Requirement packs, in order:**
1. EU AI Act and GDPR, built from the existing starter libraries
2. Southern Africa: Zimbabwe (Cyber and Data Protection Act) and South Africa (POPIA), markets already in `reg.jurisdictions`
3. UK (UK GDPR, Data Protection Act 2018, ICO AI guidance)
4. US states: Colorado AI Act, NYC Local Law 144 (automated hiring tools), California rules on automated decisions
5. Others as pilot organisations need them: Kenya, Nigeria, Brazil (LGPD), Singapore, Canada
6. Voluntary standards, alongside all of them: ISO/IEC 42001 and NIST AI RMF

Every pack is checked against the official text before it ships, and shows its last-reviewed date in the console.

**Planned database additions:** `reg.documents_uploaded` (file, type, owner, version), `reg.ai_systems` (the inventory: purpose, role, risk tier, data, deployed markets), `reg.requirements` (pack, jurisdiction, effective date, applies-to conditions, expected evidence, source, reviewed date), `reg.applicability` (system × requirement, reason, confirmed by), `reg.assessments` (rating, quotes, verification result, gap, suggested fix, decision, who, when). `reg.policy_clauses` from phase 5 reuses the uploaded documents.

**How it will be tested**, the same way as today:
- A fictional company with a governance policy, an AI inventory of 6–8 systems across EU, UK and Zimbabwe markets, and **planted gaps**: missing human oversight for a high-risk system, no DPIA for a system using health data, no transparency notice for a chatbot, and one requirement that only applies in one market
- Gates: every planted gap found; no requirement rated **Met** without a verified quote; applicability correct for every system and market; nothing applied from a framework before its effective date
- Prompt-injection test: a policy document that tells the model to rate everything as met

**Things to settle early:**
- **Confidential documents.** Policies and inventories are sensitive, and assessing them sends text to the AI provider. Offer a choice of provider, including one the organisation runs itself, and say plainly which provider sees what.
- **Not legal advice.** The output is a gap analysis for a person to review, with the source and last-reviewed date of every requirement shown.
- **Copyright.** Packs summarise standards such as ISO/IEC 42001; they don't reproduce them. Each source's licence is checked.

**Out of scope:** certifying compliance, legal sign-off, and editing the organisation's policies (that is phase 5, and always needs approval).

**Open questions:** which inventory format pilot organisations already keep (spreadsheet, GRC tool, CMDB), how many systems a typical inventory has, and whether the report should follow a specific audit format.

### Phase 5: policy impact and update drafts

Phase 5 builds on phase 4: the uploaded policies and their links to requirements are already in place, so this phase adds the clause index, drafting and write-back.

Today the tracker stops at **"this change affects these controls"**, and a Jira task goes to each control owner. Someone still has to find the policy wording that implements each control, work out what to change and get the change approved. That is usually the slowest part of keeping up with regulators.

**Goal:** when a reviewer approves a change, the tracker finds the policy clauses it affects, drafts the update to each one and sends the draft to the policy owner for approval. Once approved, the update is written back to the policy document as a **suggestion**, with a full audit trail.

The design rule stays the same: **code finds and checks; the AI reads and drafts; a person decides.** The tracker never publishes a policy change on its own.

```mermaid
flowchart LR
    A[Brief approved<br/>POST /reg/decide] --> I[Find affected clauses<br/>control → clause links]
    I --> G[Gap check<br/>obligations with<br/>no clause]
    I --> D[Claude Opus<br/>draft update per clause<br/>with the regulator's quote]
    D --> V[Verify draft<br/>clause exists · quote exact ·<br/>edit stays inside the clause]
    V --> R[Policy owner review<br/>current · proposed · reason]
    R -->|approve| W[Write back as suggestion<br/>tracked change · draft page]
    R -->|reject| X[Recorded with note]
    W --> J[Linked to the Jira task<br/>and the audit trail]
```

| Step | What it does | Who does it |
|---|---|---|
| **1. Connect** | A read-only connector imports policies from where they live. The first one will be a local folder of Word/Markdown files, then SharePoint/Word, Confluence or Google Docs, depending on what early users have | Code |
| **2. Index** | Splits each policy into clauses (`AI Risk Policy §4.2`), keeps the clause text and a fingerprint, and links clauses to controls in `reg.controls`. The AI suggests links and a person confirms them once | Code + AI + person |
| **3. Impact** | For an approved change, lists every clause linked to its affected controls | Code |
| **4. Gaps** | Flags an obligation in the brief with **no** clause covering it: a missing policy, not just an outdated one | Code + AI |
| **5. Draft** | Claude Opus proposes new wording for each affected clause and gives the source quote and the reason | AI |
| **6. Verify** | Code checks that the clause exists and hasn't changed since it was indexed, that the quote matches the source word for word, and that the edit only touches that clause. A draft that fails a check is flagged, as briefs are today | Code |
| **7. Approve** | The clause owner sees the current wording, the proposed wording and the regulator's quote side by side, then approves, edits or rejects | Person |
| **8. Write back** | Approved wording goes back as a **tracked change** (Word/SharePoint), a **suggestion** (Google Docs) or a **draft version** (Confluence), never as a published edit. It links to the Jira task, and the decision is stored | Code |

**Planned database additions:** `reg.policies` (document, owner, source system, version), `reg.policy_clauses` (clause id, text, fingerprint), `reg.clause_controls` (confirmed control ↔ clause links), `reg.policy_drafts` (proposed text, quotes, verification result, decision, who, when, write-back reference).

**How it will be tested**, the same way as today:
- Sample policies for the fictional Contoso Pay, with planted outdated clauses and one deliberately missing policy
- Gates: every affected clause found, the missing policy flagged as a gap, every draft quote verified, no edit outside its clause, nothing written back without approval
- Prompt-injection test: a policy clause that tells the model to rewrite other clauses

**Out of scope:** publishing policy changes without approval, rewriting whole documents, and legal sign-off. The drafts help the policy owner; they don't replace them.

**Open questions:** which policy platform to support first, how clause numbering works in real policy documents (headings, numbered paragraphs, tables), and how to handle a policy that has changed since it was indexed (re-index and re-draft, or flag it for review).

### Later

- A labelled set of 30–50 real past publications per market to measure triage on real data
- A daily email digest, plus a "checked, nothing changed" message so silence never means a broken run
- A weekly digest per control owner and per policy owner
- Close Jira tasks automatically once the policy update is approved and the control owner confirms it has been put in place
- Semantic search across past changes and policies (pgvector): "what else changed on AI transparency this quarter, and which of our clauses cover it?"

---
Part of [AI Workflow Automation](../../README.md) by **Trevor Kauyu**.
