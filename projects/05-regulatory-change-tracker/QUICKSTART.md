# Quickstart: your first brief in about 10 minutes

The regulatory change tracker watches regulators' websites for new and amended publications about AI, data protection and data governance. It shows you only the changes that matter to your organisation, each with a short brief your team reviews and approves. Every quote in a brief is checked against the source.

This guide gets you from download to a reviewed brief, using the built-in demo: five fictional regulators and a fictional company. Setting it up for your own organisation comes after, in the browser.

**You need:** Docker Desktop (or Docker Engine with Compose v2.24 or later), about 3 GB of disk space, and an API key for **one** of:
- **Anthropic** (Claude): about $0.25 for the demo run with changes. Create a key at console.anthropic.com.
- **NVIDIA** (build.nvidia.com): free trial credits, with a request rate limit. Create a key on any model's page with "Get API Key".

## 1. Download (1 minute)

```bash
git clone https://github.com/Travoltah/ai-workflow-automation.git
cd ai-workflow-automation/projects/05-regulatory-change-tracker
cp .env.example .env
```

## 2. Fill in `.env` (2 minutes)

Open `.env` in a text editor and set:

| Line | What to put |
|---|---|
| `POSTGRES_PASSWORD` | Any long random password |
| `N8N_ENCRYPTION_KEY` | Any long random string (keep it: n8n uses it to encrypt the stored keys) |
| `CONSOLE_PASSWORD` | The password you'll sign in to the setup console with |
| `ANTHROPIC_API_KEY` **or** `NVIDIA_API_KEY` | Your key |

To make random values: `openssl rand -hex 24`, or on Windows PowerShell `[guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')`.

## 3. Start it (3–5 minutes the first time)

```bash
docker compose --profile demo up -d --build
```

This starts the database, n8n, the collector, the setup console and the two mock services. It also creates the n8n credentials from `.env` and switches the workflow on. You don't need to open n8n.

**If Docker says a port is already allocated**, another app is using it. Set a free port in `.env` (`CONSOLE_PORT`, `N8N_PORT`, `MOCK_REGULATORS_PORT` or `MOCK_JIRA_PORT`) and run the command again. The addresses below change to match.

## 4. Open the setup console (1 minute)

Go to **http://localhost:8080** and sign in as `admin` with your `CONSOLE_PASSWORD`.

The **Overview** page runs a setup check. Everything should be green except the profile, controls and sources, which are still the demo's.

**Using NVIDIA?** Open **Settings**, choose **NVIDIA** as the AI provider, and save. The models change to Nemotron 3 Ultra.

## 5. See it find changes (3 minutes)

1. On the Overview page, click **Run now**. This first run records a baseline of every demo publication. It makes no AI calls and costs nothing.
2. Tell the fictional regulators to publish changes: open **http://localhost:8090/_scenario?name=day2**.
3. Click **Run now** again. In a minute or two it detects 10 changes, screens out the irrelevant ones, and writes a brief for each relevant change.
4. Click **Review queue ↗** at the top of the console.

You should see about 6 briefs. Each has dates, obligations and the controls to review, every one backed by a quote from the publication. A brief the automatic check wasn't happy with is marked **flagged**, with the reason.

5. Approve one: enter your name, answer **"Was this brief useful?"**, and click **Approve**. The tracker creates one task per affected control in the mock Jira (see **http://localhost:8089/_state**).
6. Click **Report ↗** for the run summary: deadlines across markets, what changed, and the status of every source.

That's the whole loop: detect, screen, brief, check, review, assign.

## 6. Find the gaps in a company's governance (3 minutes)

The second half of the tracker assesses an organisation's own documents against the laws that apply to it.

1. In the console, open **Gap assessment** and click **Load the demo set**. This loads the fictional Contoso Pay: six AI systems used across the EU, the UK, South Africa and Zimbabwe, two policies and a DPIA, plus the law packs (EU AI Act, GDPR, UK GDPR and DPA 2018, POPIA, Zimbabwe CDPA). The voluntary standards (ISO/IEC 42001, NIST AI RMF) are not loaded; import them on the same page if you want them, and they apply in every market.
2. Click **Review what applies and start an assessment**. Each AI system shows the requirements that apply to it **in the markets where it is used**, with the reason. For example, the CV screener is used only in Zimbabwe, so no EU or UK requirement applies to it.
3. Click **Start the assessment**. In about a minute you get a gap register: each requirement rated **Met**, **Partly met**, **Gap** or **No evidence**, with quotes from the documents, a suggested fix and draft policy wording.
4. Open **By theme** to see gaps one action can close across several laws, such as the breach deadline (Zimbabwe 24 hours, EU 72 hours: meet 24).
5. Accept a few gaps (name an owner if you like) and dismiss one with a reason. Each accepted gap becomes a task in the mock Jira, and its key appears on the gap. Then open **Report ↗**.
6. To see it stay current: in the **Review queue ↗**, approve a change such as the EU breach guidance. Back on the assessment, **Since this assessment** lists the requirements it is about. Click **Update**: only those are re-checked, and everything else, decisions and Jira tasks included, is carried over.

For your own organisation, upload your AI inventory (download the template on the **AI inventory** page) and your policies (Word, PDF or Markdown). The relevant passages are sent to your AI provider when you assess, so check that's allowed for those documents first.

## 7. Set it up for your organisation (when you're ready)

On the Overview page, click **Set up for my organisation**. This switches off the fictional regulators. Then, still in the console:

1. **Profile:** your markets, the markets you watch, how you use AI and the data you handle.
2. **Controls:** import a starter library (NIST AI RMF, EU AI Act, GDPR, ISO/IEC 42001), remove what doesn't apply, and give each control an owner. You can also upload your own as CSV.
3. **Sources:** switch on tested regulator feeds for your markets, or add your own. **Test** shows what the tracker would read before you save it.
4. **Settings:** your real Jira project (put `JIRA_EMAIL` and `JIRA_API_TOKEN` in `.env`), a Slack webhook, and the briefs-per-run cap.

From then on it runs every morning at 07:00 (the `TIMEZONE` in `.env`). Runs with nothing new cost nothing.

## Stuck, or did it work?

- The console's **Overview** page names what's wrong and links to the page that fixes it.
- The README's [Troubleshooting](README.md#troubleshooting) section covers the common problems.
- **Please tell us how it went**, especially if it didn't work. Open the console's **Feedback** page and click **Send an install report**, or [open an issue](https://github.com/Travoltah/ai-workflow-automation/issues/new?template=reg-tracker-install-report.yml). It takes about 2 minutes and is the most useful thing you can do for the project.

The briefs and gap assessments are written by AI and checked by code. They are not legal advice: confirm against the source before you act.
