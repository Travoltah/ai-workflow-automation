# Hosting the public read-only demo

A public copy of the tracker with the fictional demo data, so people can look around before installing it. Visitors can open every console page (including the gap assessment and its report), the review queue and the report. Nothing can be changed: saving, runs and decisions are refused, and the n8n editor is never exposed.

**Use a dedicated server with demo data only.** In read-only mode the console opens without a password. Never turn it on for an install that holds an organisation's own profile, controls or settings.

## What it runs

`docker-compose.public-demo.yml` adds three things to the normal stack:

| Part | What it does |
|---|---|
| **Caddy** | HTTPS (automatic certificate) on ports 80 and 443. Passes only `GET` and `HEAD` requests to the console and to the two read-only n8n pages (`/webhook/reg/review`, `/webhook/reg/report`). Every other method gets 403. The n8n editor, REST API and other webhooks get 404. It also sends `noindex` and basic security headers. |
| **Console in read-only mode** | `CONSOLE_READ_ONLY=true`: no sign-in, a "read-only demo" banner, and every form submission refused. This is a second safeguard behind Caddy. |
| **Local-only ports** | The console, n8n, mock regulators and mock Jira listen on `127.0.0.1` only. Reach n8n with an SSH tunnel if you need it. |

Tested locally on 2026-12-10 with `DEMO_SITE=:80` on port 8088:
- Console pages, the review queue and the report: 200.
- `POST` to the console, `/webhook/reg/decide` and `/webhook/reg/run`: 403.
- `/rest/*`, `/signin`, `/healthz` and other webhooks: 404.

## Steps

1. **A server.** Any Linux VM with Docker and 2 GB of RAM. Point a DNS name at it (for example `reg-tracker-demo.example.com`), and open ports 80 and 443.
2. **Get the code and fill in `.env`** as in the [quickstart](../QUICKSTART.md), then add:

   ```bash
   DEMO_SITE=reg-tracker-demo.example.com
   DEMO_PUBLIC_URL=https://reg-tracker-demo.example.com
   CONSOLE_PASSWORD=<still required by the normal stack; not used in read-only mode>
   ```

   NVIDIA's free tier is enough for the demo: set `NVIDIA_API_KEY`, and the seed script switches the provider for you if you pass `--nvidia` (or choose NVIDIA in Settings before seeding).
3. **Start it:**

   ```bash
   docker compose --profile demo -f docker-compose.yml -f docker-compose.public-demo.yml up -d --build
   ```

4. **Fill it with a day of fictional changes**, briefs and one approved decision:

   ```bash
   ./scripts/seed-public-demo.sh
   ```

   It resets the tracker's data, runs the baseline, switches the mock regulators to day 2, runs again, and approves one brief. It then loads the fictional company's AI inventory and documents and runs a governance gap assessment, so visitors can browse **Gap assessment** too. Run it again whenever you want fresh results. With NVIDIA it costs nothing; with Claude, about $0.25 for the briefs (the gap assessment has not yet been run on Claude).
5. **Open `https://<your domain>`** and check it as a visitor would.

The daily 07:00 run keeps going in the demo. The mock regulators publish nothing new, so those runs make no AI calls.

## Before you share the link

- Check the Overview page's setup check. On a demo it shows the AI key as accepted and the demo profile as fictional, and nothing else should be red.
- Open the review queue and click **Approve** on a brief: you should get the 403 "read-only demo" message.
- Confirm `https://<your domain>/rest/workflows` returns 404.

## Licensing note

The demo runs n8n, which is under the [Sustainable Use License](https://docs.n8n.io/sustainable-use-license/), not an OSI open-source licence. Self-hosting n8n to run your own workflow is generally within it. Check the current licence terms for your situation before you host anything publicly. See the README's [Licence](../README.md#licence) section.
