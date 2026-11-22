# Build guide: Content Studio

Two parts work together: the **website** (Next.js on Vercel: the admin pages, the API, the style check, the image renderer and the database) and **n8n** (on your machine: Claude and the social platform calls). You can test everything against the **mock social APIs** before connecting a real account, and you can connect platforms one at a time: approved posts for platforms n8n isn't connected to wait in the admin, ready to copy and post by hand.

## 1. Website

The Content Studio is part of the portfolio website. On a fresh copy:

1. **Database.** Apply the migrations (they add `StudioSettings`, `StudioTopic`, `StudioItem`, `StudioPost` and `StudioComment`):
   ```bash
   npx prisma migrate deploy        # production: run it with the production DATABASE_URL
   npx prisma migrate dev           # local development
   ```
2. **Token.** n8n authenticates with a shared secret. Generate one (at least 24 characters) and add it as `STUDIO_API_TOKEN` to `.env` locally and to the Vercel project's environment variables:
   ```bash
   node -e "console.log(require('crypto').randomBytes(32).toString('base64url'))"
   ```
3. **Images.** Approved covers (PNG, plus a JPEG copy for Instagram) and infographics are stored in Vercel Blob (`BLOB_READ_WRITE_TOKEN`, public store) on Vercel, and in `public/uploads/studio` locally. Facebook, Instagram and Threads download the cover from its URL, so on real platforms the website must be the public (Vercel) one. The image fonts (Inter, SIL Open Font License) are bundled in `src/lib/studio/fonts`.
4. **Settings.** In `/admin/studio/settings`: the schedule and timezone, which **platforms** to write for by default, your **voice notes** (stories you're happy to mention, words you never use, topics to avoid), the **name and titles** printed on images, and the topic queue.

Check: `curl -H "Authorization: Bearer $STUDIO_API_TOKEN" https://<your-site>/api/studio/jobs` returns JSON; without the header it returns 401.

## 2. n8n

```bash
cp .env.example .env          # fill in the passwords and N8N_ENCRYPTION_KEY
docker compose --profile test up -d --build      # n8n + its database + the mock social APIs
```

Open n8n (http://localhost:5678), import `workflows/01-linkedin-content-studio.json`, and create two credentials to start with:

| Credential | Type | Value |
|---|---|---|
| Website token | **Header Auth** | Name `Authorization`, value `Bearer <STUDIO_API_TOKEN>`. Select it on every node that calls `/api/studio` (Check in, Check style, Submit draft, Report post, …) |
| Anthropic | **Anthropic** | your API key. Select it on the four "… with Claude" nodes |

Platform credentials are in step 4. In the **Settings** node:

| Setting | Mock testing | Real use |
|---|---|---|
| `siteUrl` | `http://host.docker.internal:3000` (website on `npm run dev`) | `https://<your-site>` |
| `platforms` | `LINKEDIN,X,FACEBOOK,INSTAGRAM,THREADS,BLUESKY` | only the platforms you've connected, e.g. `LINKEDIN,BLUESKY` |
| `linkedinApi` / `linkedinVersion` | `http://mock-social:8000` / any `YYYYMM` | `https://api.linkedin.com` / a current month from LinkedIn's [versioning page](https://learn.microsoft.com/en-us/linkedin/marketing/versioning) |
| `readComments` | `true` | `false` unless your LinkedIn app has `r_member_social` |
| `xApi` | `http://mock-social:8000/x` | `https://api.x.com` |
| `graphApi` / `graphVersion` / `facebookPageId` | `http://mock-social:8000/facebook` / `v24.0` / `1000001` | `https://graph.facebook.com` / a current [Graph API version](https://developers.facebook.com/docs/graph-api/changelog) / your Page's id |
| `instagramApi` / `instagramUserId` | `http://mock-social:8000/instagram` / `17840000000000001` | `https://graph.instagram.com` / your Instagram user id |
| `threadsApi` / `threadsUserId` | `http://mock-social:8000/threads` / `me` | `https://graph.threads.net` / `me` |
| `blueskyApi` | `http://mock-social:8000/bluesky` | `https://bsky.social` |
| `model` | `claude-opus-5-5` | `claude-opus-5-5` |

Activate the workflow. It checks in every 30 minutes from 07:00 to 22:30 (edit the cron in **Every 30 minutes**), and tells the website which platforms it posts to. To start a run now: `curl -X POST http://localhost:5678/webhook/studio/run`.

> **Database wake-ups.** Each check-in queries the website's database. On Neon's free plan the database sleeps after 5 idle minutes; a 30-minute interval keeps it mostly asleep.

## 3. Test against the mock

For the mock, every platform node can use one **Header Auth** credential with `Authorization: Bearer mock-token`, and **Bluesky: sign in** a **Custom Auth** credential with `{"body": {"identifier": "mock.bsky.social", "password": "mock-app-password"}}`.

```bash
# offline: the Code nodes against real Claude responses (no API calls)
node evaluation/test-guardrails.js

# live: about $0.25 of Claude calls. You approve in between, as in real use.
export STUDIO_API_TOKEN=...            # same as the website's
python evaluation/evaluate.py draft      # then approve both drafts in /admin/studio/review (all platforms ticked)
python evaluation/evaluate.py publish    # then approve the genuine replies in /admin/studio/comments
python evaluation/evaluate.py replies
```

The mock's request log and state are at http://localhost:8010/_log and /_state. Website unit tests for the style rules, platform limits, timezones, the schedule and LinkedIn links: `npx vitest run tests/studio-*.test.ts` in the website repository.

## 4. Connect your accounts

Connect only the platforms you want; add each to `platforms` in the Settings node once its credential works. Do a first real post with something low-stakes on each.

### LinkedIn (personal profile)
1. At [linkedin.com/developers](https://www.linkedin.com/developers/apps), **create an app**. LinkedIn requires a Company Page to associate it with; any page you administer works.
2. Under **Products**, add **Sign In with LinkedIn using OpenID Connect** and **Share on LinkedIn** (both self-serve).
3. Under **Auth**, add n8n's OAuth redirect URL (shown when you create the credential, e.g. `http://localhost:5678/rest/oauth2-credential/callback`).
4. In n8n, create a **LinkedIn OAuth2 API** credential with the Client ID and Secret (Organization Support off), sign in, and select it on: Who am I, LinkedIn: start image upload, LinkedIn: upload cover, LinkedIn: create post, Post reply, Like comment, Read comments.

**Comments without `r_member_social`.** On LinkedIn, open a comment's ··· menu, **Copy link to comment**, and paste it with the comment text in `/admin/studio/comments`. n8n drafts the reply; after you approve it, n8n posts it in the right thread and likes the comment.

### X
1. At [developer.x.com](https://developer.x.com), create a project and app. **Posting through the X API is paid**: check the current plans and pricing before you start.
2. Under **User authentication settings**: OAuth 2.0, type **Web App**, callback URL = n8n's OAuth redirect URL. Copy the Client ID and Secret.
3. In n8n, create an **OAuth2 API** credential: grant type **PKCE**, authorization URL `https://x.com/i/oauth2/authorize`, access token URL `https://api.x.com/2/oauth2/token`, scope `tweet.read tweet.write users.read media.write offline.access`, authentication **Header**. Connect, and select it on **X: upload image** and **X: create post**.

### Facebook (a Page)
Facebook's API can't post to personal profiles, only to **Pages** you manage.
1. At [developers.facebook.com](https://developers.facebook.com), create an app (type **Business**) and add **Facebook Login for Business**.
2. In the **Graph API Explorer**, get a User token with `pages_show_list`, `pages_read_engagement` and `pages_manage_posts`, exchange it for a long-lived token, then call `GET /me/accounts` to get your Page's **id** and **Page access token** (a Page token from a long-lived user token doesn't expire).
3. In n8n, create a **Header Auth** credential: `Authorization` = `Bearer <Page access token>`, select it on **Facebook: create post**, and set `facebookPageId`.

### Instagram (professional account)
Instagram's API needs a **Business or Creator** account (switching is free in the app).
1. In the same Meta app, add **Instagram** → **API setup with Instagram login**, add your account as a tester, and generate a token with `instagram_business_basic` and `instagram_business_content_publish`.
2. `GET https://graph.instagram.com/me?fields=user_id,username` with that token gives your `instagramUserId`.
3. In n8n, a **Header Auth** credential `Authorization` = `Bearer <token>` on **Instagram: create container**, **Instagram: publish** and **Instagram: get link**. Instagram tokens last 60 days: refresh them with `GET https://graph.instagram.com/refresh_access_token?grant_type=ig_refresh_token&access_token=<token>`.

### Threads
1. In a Meta app with the **Threads API** use case, add your Threads account as a tester and generate a token with `threads_basic` and `threads_content_publish`.
2. In n8n, a **Header Auth** credential `Authorization` = `Bearer <token>` on **Threads: create container**, **Threads: publish** and **Threads: get link**. Threads tokens also last 60 days and can be refreshed.

### Bluesky
1. In Bluesky: **Settings → Privacy and security → App passwords → Add**. Never use your main password.
2. In n8n, a **Custom Auth** credential: `{"body": {"identifier": "you.bsky.social", "password": "<app password>"}}`, selected on **Bluesky: sign in**.

## 5. Day to day

- **Generate now:** Overview → topic, a short description and the platforms → the draft appears at the next check-in.
- **Review:** the **Review** tab opens the oldest draft. Each platform's text is editable with the style check running as you type; untick any platform to leave it out. **Approve** saves your edits and approves in one click, then opens the next draft. Approving an article publishes it on the website straight away; the posts follow at the next check-in.
- **Post it yourself:** for platforms n8n isn't connected to, the Overview lists each approved post with **Copy text**, **Download image** and **Open X / Threads / Bluesky / LinkedIn** (with the text filled in). Mark it as posted when done.
- **History:** every item with its status on each platform, the full article and post texts, filters by status, platform and format, and a search. A second view lists every comment and reply.
- **Replies:** approve, edit or skip each one in Comments, or **Approve all** that pass the style check.
- **Costs:** about $0.13 per article and $0.08 per post with six platform versions each, under $0.01 per reply. Each item shows its cost.

## Troubleshooting

| Symptom | Cause |
|---|---|
| "Hasn't checked in yet" in the admin | n8n can't reach `siteUrl`, or the website token doesn't match `STUDIO_API_TOKEN` (the check-in returns 401) |
| A platform shows "you post it" although it's set up | it isn't in `platforms` in the Settings node; n8n reports the list at every check-in |
| A draft stays "Drafting" | the run failed: open the execution in n8n. The website hands the draft out again after 30 minutes, up to 3 times |
| A post shows "Failed" with the platform's message | it was tried 3 times. Fix the cause (token, setting), then **Let n8n try again**, or post it yourself |
| LinkedIn "unescaped reserved character" | the text reached LinkedIn without little-text escaping: check **LinkedIn: build post** wasn't edited |
| LinkedIn 426 | `linkedinVersion` is too old. Use a current month |
| Instagram "only JPEG" or Facebook/Threads "media download failed" | the cover URL isn't public: real platforms need the website on Vercel with Blob storage |
| 401 / 190 "invalid token" on Instagram or Threads | the 60-day token expired: refresh it |
