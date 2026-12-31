# Hosting the tracker for invited people

A hosted copy that people you invite can sign in to. They can upload an AI inventory and governance documents, run gap assessments, review gaps, and use the review queue and report. It suits demos to prospective clients.

For an open, look-but-don't-touch link that anyone can browse, use the [read-only public demo](public-demo.md) instead.

## What it runs

`docker-compose.server.yml` adds the following to the normal stack:

| Part | What it does |
|---|---|
| **Caddy** | Serves HTTPS on ports 80 and 443, with an automatic certificate. It asks for a login on every page. It passes the console, the review queue, decisions and the report through. The n8n editor, its REST API and the run and assessment webhooks get 404. Uploads of 13 MB or more get a 413 "too large" message. Changes sent from another site's page get 403. It also sends `noindex` and basic security headers. |
| **Named logins** | `deploy/users/users.txt` holds one line per person: a name and a bcrypt hash. Caddy and the console both check this file, so the console still refuses anyone who reaches it without going through Caddy. The **Activity** page shows who changed what. |
| **Daily limit** | `MAX_ASSESSMENTS_PER_DAY` (default 5) caps new assessments and updates per day, so the AI bill can't run away. Retries of failed calls don't count towards it. |
| **Local-only ports** | The console, n8n and the mocks listen on `127.0.0.1` only. To open the n8n editor, use an SSH tunnel. |

**Everyone shares one workspace.** Everyone signed in sees the same company, documents and results. Before you demo to a new client, remove the previous client's documents and inventory, or load the fictional demo company. Don't let two clients use the copy at the same time.

## Logins

```bash
./scripts/manage-users.sh add <name>       # makes a random password and prints it once; send it to the person privately
./scripts/manage-users.sh remove <name>    # takes effect at once
./scripts/manage-users.sh list
```

The script hashes passwords in a throwaway Docker container and reloads Caddy. Nothing needs to be installed on the server. The stack won't serve any page until at least one login exists.

## On a server

1. **Get a server.** Any Linux VM with Docker and 2 GB of RAM will do. Point a DNS name at it and open ports 80 and 443.
2. **Get the code and fill in `.env`** as in the [quickstart](../QUICKSTART.md), then add:

   ```bash
   SERVER_SITE=reg-tracker.example.com
   SERVER_PUBLIC_URL=https://reg-tracker.example.com
   MAX_ASSESSMENTS_PER_DAY=5
   ```

3. **Add your own login:** `./scripts/manage-users.sh add <your name>`.
4. **Start the stack:**

   ```bash
   docker compose --profile demo -f docker-compose.yml -f docker-compose.server.yml up -d --build
   ```

5. **Open `https://<your domain>` and sign in.** In **Settings**, choose the AI provider. NVIDIA's free tier works.

## A local copy to test it first

You can run a second, separate copy on the same computer as your everyday stack. It has its own containers, database and volumes, under the project name `reg-local-copy`, so the everyday stack and its data aren't touched.

1. Create `.env.local-copy`. Git ignores this file.

   ```bash
   SERVER_SITE=:80
   SERVER_HTTP_PORT=8095
   SERVER_HTTPS_PORT=8096
   SERVER_PUBLIC_URL=http://localhost:8095
   CONSOLE_PORT=8083
   N8N_PORT=5682
   MOCK_REGULATORS_PORT=8093
   MOCK_JIRA_PORT=8094
   ```

2. Set the compose command once per terminal, add a login, and start the copy:

   ```bash
   export COMPOSE="docker compose -p reg-local-copy --env-file .env --env-file .env.local-copy -f docker-compose.yml -f docker-compose.server.yml -f docker-compose.local-copy.yml"
   ./scripts/manage-users.sh add owner
   $COMPOSE --profile demo up -d --build
   ```

3. Open http://localhost:8095 and sign in.

To stop it, run `$COMPOSE --profile demo stop`. To delete it and all its data, run `$COMPOSE --profile demo down -v`.

Tested locally on 2026-12-30:
- **Sign-in:** without a login or with a wrong password, pages got 401. With a login, the console, the review queue and the report got 200. The console's own port still asked for a login.
- **Blocked paths:** `/rest/*` and the run and assessment webhooks got 404. A change sent from another site got 403.
- **Uploads:** a 20 MB upload got 413 with a message, and a small document uploaded normally.
- **Logins:** a login added with the script worked straight away. Once removed, it got 401 from both Caddy and the console.
- **Everyday stack:** it kept running throughout.
