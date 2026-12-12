# Quickstart video: script and shot list

A 3-minute screen recording that shows the whole loop on the demo data: install, the setup check, a run that finds changes, a verified brief, approval, the Jira task and the report. The aim is that a compliance lead can tell in 3 minutes whether it's worth 10 minutes to install it.

**Before recording:**
- Run `docker compose down -v` for a clean start, and have `.env` already filled in. Don't show it on screen: it holds keys.
- Use a 1920×1080 screen, the browser at 110% zoom, a terminal with a large font, and notifications off.
- Use NVIDIA (free) or Claude. The run with changes takes 1–3 minutes, so cut the wait.
- Speak plainly. No music under the voice.

| # | Time | On screen | Narration |
|---|---|---|---|
| 1 | 0:00–0:15 | A regulator's page next to a spreadsheet of controls | "Regulators publish new rules and quietly amend old guidance every week. Someone has to notice, work out whether it matters, and tell the people who own the affected controls. This tracker does the noticing and the first draft, and keeps a person in charge of the decision." |
| 2 | 0:15–0:35 | Terminal: `docker compose --profile demo up -d --build`, containers starting (sped up) | "It runs on your own machine or server. One command starts everything: the database, the workflow, a collector that reads regulators' websites, and a setup console. Your data stays with you." |
| 3 | 0:35–0:55 | Console Overview: the setup check, mostly green, with the demo banner | "The setup console checks every part and tells you what's left to do. It starts with a demo: five fictional regulators and a fictional fintech operating in Europe, the UK, South Africa and Zimbabwe." |
| 4 | 0:55–1:15 | Click **Run now**, then open `/_scenario?name=day2`, then **Run now** again (cut the wait) | "The first run just records what's there today. It's free, with no AI involved. Then the regulators publish: a new AI transparency guideline, an amended breach-notification rule, a consultation on biometric checks, and some noise, like an office closure." |
| 5 | 1:15–1:50 | The review queue: scroll a brief, hover over a quote, show a flagged brief and the reason | "Ten changes came in. The tracker screened out the noise and wrote a brief for each one that matters: the deadline, what organisations must do, and which of your controls to review. Every date and obligation comes with a quote, and code checks each quote word for word against the publication. When something doesn't check out, it's removed and the brief is flagged, so you know where to look." |
| 6 | 1:50–2:10 | Type a name, choose "Useful: yes", click **Approve**, then the mock Jira tasks | "A person decides. Approve, and it opens one task per affected control, assigned to the control owner, with the deadline. Dismiss, and nothing is created." |
| 7 | 2:10–2:30 | The report: deadlines across markets, source status | "The report shows every deadline across your markets and the health of every source, including one that's failing on purpose." |
| 8 | 2:30–2:50 | Console: Profile, a starter control library, the source catalogue with **Test** | "To use it for real, you set it up in the browser: your markets, a starter control library such as GDPR or the EU AI Act, and tested regulator feeds you switch on with one click. There's no code and no SQL." |
| 9 | 2:50–3:00 | The quickstart page and the repository link | "It's free and open source. The quickstart takes about ten minutes. If you try it, the Feedback page sends a two-minute install report. That's how it gets better." |

**On-screen captions** (for people watching muted), one per scene:
1. Regulatory changes, caught and briefed
2. One command, runs on your own machine
3. A setup check for every part
4. First run: a free baseline
5. Every quote checked against the source
6. A person decides; tasks go to control owners
7. Every deadline in one place
8. Set up in the browser, no code
9. Quickstart: about 10 minutes

**Publishing:** YouTube (unlisted is fine to start) or a LinkedIn native video. Add captions (an .srt file made from the narration above), put the repository link in the first line of the description, and embed it at the top of the README and QUICKSTART.md.
