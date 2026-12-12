# Listing in the n8n template gallery

The gallery is where n8n users look for workflows to start from. A listing points them at this project.

**A limit to be clear about:** this workflow isn't standalone. It needs the collector service (Python), the PostgreSQL schema in `init-db/`, and the console for setup. The gallery mostly lists workflows you can import and run with n8n alone. So the listing describes it as a workflow with a companion Docker stack, and sends people to the repository and its one-command install.

Check n8n's current creator guidelines before submitting; they change. At the time of writing, submissions go through the n8n Creator Hub, need a free creator account, and are reviewed by n8n.

## Submission checklist

- [ ] Export from a clean install (`docker compose down -v`, then up), so it carries no test data. The repository's `workflows/01-regulatory-change-tracker.json` is already that export: credentials are referenced by name and ID only, with no secrets.
- [ ] The sticky notes in the workflow explain the setup (`Note: overview` and `Note: AI boundary`). Their first line should link to the repository and QUICKSTART.md.
- [ ] Screenshots: `assets/review-queue.png` and `assets/report.png`.
- [ ] Link the quickstart video once it's recorded (see [video-script.md](video-script.md)).
- [ ] Choose categories: AI, Compliance / Legal, Document processing, IT Ops.

## Listing text

**Title:** Track regulatory changes and draft verified compliance briefs with AI and human approval

**Short description (one sentence):**
Watches regulators' websites for new and amended AI and data-protection publications, screens out the noise, drafts briefs whose quotes are checked by code, and opens Jira tasks for affected controls after a person approves.

**Description:**

> Compliance teams have to notice when a regulator publishes new rules or quietly amends guidance, work out whether it matters, and tell the owners of the affected controls. This workflow does the noticing and the first draft, and leaves the decision to a person.
>
> **How it works**
> 1. Every morning, a companion collector service checks regulator sources (RSS, JSON APIs, web pages) in any market and detects new and amended publications. Amended pages are compared paragraph by paragraph, and volatile lines such as "Last updated" are ignored.
> 2. One AI call screens all the changes for relevance to your organisation's profile.
> 3. For each relevant change, the AI writes a structured brief: deadlines, obligations and the controls in your library to review, each backed by a quote.
> 4. Code checks every quote word for word against the publication, checks dates are real, and checks every control exists. Anything that fails is removed and the brief is flagged.
> 5. A reviewer approves or dismisses each brief on a review page. Approval opens one Jira task per affected control, with the deadline.
> 6. A report page shows deadlines across markets and the health of every source.
>
> **AI providers:** Anthropic (Claude Haiku for screening, Opus for briefs) or NVIDIA build.nvidia.com (for example Nemotron 3 Ultra, free tier).
>
> **Tested:** 17 of 17 quality gates on planted changes in five markets, including a prompt-injection attempt. All 27 of 27 quotes were verified, at $0.24 per run with Claude or $0 with NVIDIA.
>
> **Requirements:** this workflow runs with a companion Docker stack: a collector service, PostgreSQL and a setup console. One command installs everything, including this workflow and its credentials: see the repository's QUICKSTART.md (about 10 minutes). A demo with fictional regulators is included.
>
> **Repository and quickstart:** https://github.com/Travoltah/ai-workflow-automation/tree/main/projects/05-regulatory-change-tracker
>
> Briefs are AI-drafted and code-checked; they are not legal advice.

## After it's listed

- Add the gallery link to the README and the LinkedIn post.
- Watch for install reports and issues from people who found it there. That's the phase 2 "done when" measure: someone who has never spoken to the author installs it and gets a result.
