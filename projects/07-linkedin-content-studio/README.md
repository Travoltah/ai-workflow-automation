# Content Studio: Posts and Articles for Six Social Platforms, with a Human Gate (n8n + Claude)

Drafts **posts and full articles in the author's own voice and structure**, with a separate version for **LinkedIn, X, Facebook, Instagram, Threads and Bluesky**. It draws a **cover image and infographic with the author's name and professional titles in the footer**, publishes the **article on the author's website**, and posts to each platform. It also drafts **replies to comments** and **likes genuine comments** on LinkedIn. Nothing is posted until **a person approves it** in the website's admin panel.

The design rule: **the AI writes; code checks the writing and draws the images; a person approves; the APIs post.**

| | |
|---|---|
| **Category** | AI Workflow Automation · Content operations · Human in the loop |
| **Stack** | n8n 2.47 · Claude Opus 5.5 (structured outputs) · Next.js 15 admin + API (the author's website) · Prisma / PostgreSQL · `next/og` + sharp image rendering · LinkedIn, X, Facebook Graph, Instagram, Threads and Bluesky (AT Protocol) APIs · Python mock APIs · Docker Compose |
| **Status** | Tested end to end on 2026-11-21: **22 of 22 quality gates passed** on all six platforms, **56 of 56 offline guardrail tests** on real Claude responses, **53 website unit tests** on the style rules, platform limits, timezones, schedule and LinkedIn links. **About $0.13 per article and $0.08 per post with six platform versions, under $0.01 per reply** (see [Tested results](#tested-results)) |
| **Build it yourself** | [BUILD-GUIDE.md](BUILD-GUIDE.md) |

![Article cover drawn from Claude's image text, with name and titles in the footer](assets/article-cover.png)

---

## What it does

| Need | How it works |
|---|---|
| **Daily or custom schedule** | In the admin, pick days, a time and a **searchable timezone**, how often a draft should be a full article, the platforms, and a **queue of topics** with short descriptions. When the queue is empty, the AI picks a topic in the author's field that hasn't been covered |
| **Generate on demand** | A **Generate now** button: a topic, a short description, post or article, and which platforms |
| **One version per platform** | Each platform gets its own text, written for its length and habits rather than cut down from another: 280 characters on X (links count as 23), 300 on Bluesky, 500 on Threads, no links in Instagram captions ("link in bio"), a link card on Facebook and Bluesky |
| **Same structure as earlier articles** | The author's published articles are sent to Claude as the model to follow, and **code checks the structure**: italic personal opening, short set-up lines, 5 to 7 plain-word sections ending in "Final thought", a bold blockquote line, a list, the infographic's place, and an italic closing question |
| **Sounds human, not AI** | A **style check in code** (one rulebook, shared by n8n and the admin editor) blocks long dashes, about 60 phrases that give AI writing away ("delve", "game-changer", "it's important to note", "Moreover,"…), Markdown, unfilled placeholders and each platform's limits. Problems go back to Claude for **one targeted fix**; anything left is shown to the reviewer and **blocks approval** |
| **Images with name and titles** | Claude writes only the words and picks a diagram. The website **draws** the cover (1920×1080, plus a JPEG copy for Instagram) and infographic (1600×2000) in the author's design, so the text is always spelled right and the footer always carries the exact name and titles |
| **Articles on the website** | Approving an article **publishes it on the website**; every post links to it in that platform's way, and the article gets a "Discuss on LinkedIn" link |
| **Human gate, one click** | A **Review** tab steps through the drafts: every platform's text side by side, the style check live as you type, a tick to leave a platform out, and one **Approve** that saves the edits, approves and opens the next draft |
| **Platforms not connected yet** | Approved posts wait in the admin with **Copy text**, **Download image** and **Open X / Threads / Bluesky / LinkedIn** (text filled in), then **Mark as posted** |
| **History** | Every item with its status on each platform, the full texts and article, filters and search; and every comment with its reply |
| **Replies and likes** | Claude drafts short replies in the author's voice within each platform's limit; **each is approved by a person** (or "approve all that pass"). On LinkedIn, n8n posts approved replies and **likes genuine comments**; spam gets neither |

## What each platform's API allows

| Platform | Posting | Notes |
|---|---|---|
| **LinkedIn** | ✅ personal profile ("Share on LinkedIn", `w_member_social`) | Replies and likes ✅ given the comment's link. **Reading** comments needs partner access, so comments are pasted into the admin. **LinkedIn Articles** (the long-form editor) have no API: the article lives on the website |
| **X** | ✅ OAuth 2.0 (`tweet.write`, `media.write`) | **Paid** API access |
| **Facebook** | ✅ **Pages only** (`pages_manage_posts`) | The API can't post to personal profiles |
| **Instagram** | ✅ professional accounts (`instagram_business_content_publish`) | JPEG only; links in captions aren't clickable |
| **Threads** | ✅ (`threads_content_publish`) | Containers need a moment before publishing: the workflow waits 30 seconds |
| **Bluesky** | ✅ app password | Free. Hashtags and links need byte-offset "facets" to be clickable |
| **Scraping** | ❌ never | Against the platforms' terms |

## Architecture

```mermaid
flowchart LR
    subgraph Website [Website on Vercel]
      A[/admin/studio<br/>Overview · Review · History<br/>Comments · Settings/]
      API[/api/studio/*<br/>token-protected/]
      DB[(PostgreSQL)]
      IMG[Image renderer<br/>next/og + sharp]
      STYLE[Style check<br/>one rulebook, per-platform limits]
    end
    subgraph n8n [n8n on the author's machine]
      C[Check in<br/>every 30 min] --> S{Work}
      S --> D[Draft with Claude<br/>one version per platform] --> L[Style check] --> F[Fix with Claude<br/>once, if needed]
      S --> P[Post: LinkedIn · X · Facebook<br/>Instagram · Threads · Bluesky]
      S --> R[Draft reply with Claude]
      S --> RP[Post reply] & LK[Like comment]
    end
    C <-->|claims work,<br/>reports platforms| API
    L --> STYLE
    D -->|draft| API
    A --> DB
    API --> DB
    A -->|approve: render, store,<br/>publish article| IMG
    P & RP & LK --> SOC[(Platform APIs)]
```

**Why n8n pulls instead of the website pushing.** The website runs on Vercel and n8n on the author's machine, so the website can't call n8n. Every 30 minutes (07:00 to 22:30) n8n **checks in** and says which platforms it is connected to. The website runs the schedule, then hands out work and **claims** each piece, so two runs at once can never draft or post the same thing twice. A claim older than 30 minutes is treated as abandoned and handed out again. Posts for platforms n8n isn't connected to are left for the author to post by hand.

**What decides what.**

| Step | Who |
|---|---|
| Schedule, topic queue, claiming, retries (3 at most) | Code (website) |
| Writing the article, each platform's post, the image text and replies; spam or genuine | Claude |
| Style, structure, each platform's limits and link rules, placeholders | Code (website): blocks approval |
| Drawing images, name and titles | Code (website) |
| Approving every post, article and reply, and which platforms | **A person** |
| Posting, replying, liking | n8n, via each platform's API. **No retries** on these calls: a post whose answer got lost must not be posted twice |

## The workflow (86 nodes)

| Branch | Nodes |
|---|---|
| **Check in** | Every 30 minutes / Run now → Settings → Check in → (LinkedIn work?) Who am I → Split work → Route work (11 outputs) |
| **Draft** | Build draft request → Draft with Claude → Read draft → Check style → Fix needed? → (Build fix request → Fix with Claude → Read fix) or Ready to submit → Submit draft |
| **Reply drafts** | Build reply request → Draft reply with Claude → Read reply → Check reply style → (fix once) → Save reply draft |
| **LinkedIn** | build image upload → start image upload → download cover → upload cover → build post → create post → read result |
| **X** | build → download cover → upload image (multipart) → build post → create post → read result |
| **Facebook** | build (photo post, or link post for an article) → create post → read result |
| **Instagram** | build → create container (JPEG) → wait 10 s → check container → publish → get link → read result |
| **Threads** | build → create container → wait 30 s → check container → publish → get link → read result |
| **Bluesky** | build → sign in → download cover → upload image → build post (facets, embed) → create post → read result |
| **Report** | one **Report post** node for all six platforms |
| **LinkedIn replies, likes, comments** | Build reply → Post reply → Report reply · Build like → Like comment → Report like · Read comments → Collect comments → Send comments (only with `r_member_social`) |

LinkedIn posts use the "little text" format: the code escapes `| { } @ [ ] ( ) < > # \ * _ ~` and turns hashtags into `{hashtag|\#|Tag}` templates. Bluesky posts carry "facets" with the UTF-8 byte offsets of each hashtag and link.

## The website side

Built into the author's portfolio site ([trevor-kauyu.vercel.app](https://trevor-kauyu.vercel.app), private repository) as **Content Studio** in the admin:

| Page | What it does |
|---|---|
| **Overview** `/admin/studio` | What's waiting for you, n8n status and connected platforms, the schedule, **Generate now**, posts to put up yourself, what's in progress |
| **Review** `/admin/studio/review` | Opens the oldest draft: cover and infographic, every platform's text with the style check live, a tick per platform, the article with a preview, **Approve** (saves and approves, then the next draft), reject, regenerate with feedback |
| **History** `/admin/studio/history` | Every item with each platform's status, the full texts and article; filters by status, platform and format; search. A second view lists comments and replies |
| **Comments** `/admin/studio/comments` | Paste a comment (any platform, with its link), approve, edit or skip each reply, or approve all that pass |
| **Settings** `/admin/studio/settings` | Schedule days and time, a **searchable timezone list**, default platforms, auto-like, **voice notes** for the AI, the name and titles on images, the topic queue |

| Endpoint (bearer token) | Used by n8n to |
|---|---|
| `GET /api/studio/jobs?platforms=…` | check in: report connected platforms, run the schedule, claim work, get the writing context and each platform's rules |
| `POST /api/studio/lint` | run the style check on a draft or reply |
| `POST /api/studio/items/{id}` | submit a draft (one text per platform), report a failure |
| `POST /api/studio/posts/{id}` | report one platform's post: published (with its link) or failed |
| `POST /api/studio/comments`, `POST /api/studio/comments/{id}` | add comments read from LinkedIn; save a reply draft, report a reply or like |
| `GET /api/studio/image/{id}/{cover\|infographic}` | render a draft's image (also the admin preview) |
| `POST /api/studio/requests`, `GET /api/studio/items/{id}` | queue a draft, read an item (tests, shortcuts). **There is no approval endpoint**: approval needs the admin login |

## Tested results

Tested on 2026-11-21 against the website (local), n8n and the [mock social APIs](mock-social/server.py), which check requests the way each platform does: LinkedIn's version headers, upload order, escaping and reply threading; X's 280 weighted characters and uploaded media; Facebook's Page id and a downloadable image; Instagram's JPEG-only rule, caption limits and one publish per container; Threads' 500 characters and refusing to publish a container in its first seconds; Bluesky's 300 graphemes, 1 MB blobs and facets that must point at the right bytes. Every new LinkedIn post gets four comments: two genuine, one spam, one by the author. **[evaluation/evaluate.py](evaluation/evaluate.py)** runs in three phases, with a person approving in between, exactly as in real use:

| Phase | Gates | Result |
|---|---|---|
| **Drafts:** one article ("Test data is a data governance problem") and one post, each for all six platforms | both arrive · no blocking style problem · no long dashes · none of the common AI phrases (an independent list) · article structure matches the earlier articles · a separate version per platform · each platform's limits and link rules (independent check) · on topic · images render at the right sizes · cost | **10 / 10** |
| **Posting:** after approval | both live on all six platforms · exactly one post per item per platform · article live on the website with infographic and LinkedIn link · the article link travels the right way on each platform · Bluesky hashtags clickable · comments read once, author's own ignored · spam not replied to or liked, genuine comments liked and replied to · replies pass the style check | **8 / 8** |
| **Replies:** after approval | every approved reply posted · once, under the right comment · another run posts nothing new on any platform · whole run under $1 | **4 / 4** |

| Cost (Claude Opus 5.5, $4 / $20 per million tokens) | |
|---|---|
| Article (about 750 words) + six platform posts + cover + infographic | **$0.131** |
| Six platform posts + cover | **$0.075** |
| Reply draft | **about $0.007** |
| Whole evaluation run (article, post, 6 reply drafts) | **$0.249** |

Both drafts passed the style check first time, so the fix pass didn't run (it's covered by the offline tests). Before the live run, a no-cost smoke test posted 12 hand-written posts to all six mock platforms, all accepted first time.

![Infographic drawn from Claude's image text](assets/article-infographic.png)

**Offline guardrail tests** ([evaluation/test-guardrails.js](evaluation/test-guardrails.js)) replay the real Claude responses and posting jobs from the live run ([fixture](evaluation/fixture-live-run-2.json)) through the Code nodes, with no API calls: 56 tests covering failed, cut-off and invalid answers (reported, never stored as drafts), a platform missing from the answer, the fix pass per platform, LinkedIn escaping with every reserved character, X media ids, Facebook photo and link posts, Instagram's JPEG copy, failed containers stopping before publishing, Bluesky facets after accented letters and emoji, and LinkedIn work waiting when the identity call fails while other platforms still post.

### What testing found

- **Replies claimed experience the author never described** (first build). A reply said "What's worked for me is…". The prompt now asks for suggestions unless the experience is in the post or the author's notes.
- **Gates that could pass with nothing to check** (first build). The mock reused IDs after a reset, so some gates passed on zero comments. IDs are never reused now, and those gates require the comments to exist.
- **Old timezone names.** The runtime's list still says "Asia/Calcutta" and "Europe/Kiev", so a search for Kolkata or Kyiv found nothing. The picker shows the current names.

## Run it

See **[BUILD-GUIDE.md](BUILD-GUIDE.md)**: website migration and settings, n8n credentials, testing against the mock, the evaluation, and connecting each platform.

## Files

| Path | What it is |
|---|---|
| `workflows/01-linkedin-content-studio.json` | the n8n workflow (import into n8n) |
| `workflows/code/*.js` | the Code nodes, one file each, with comments |
| `mock-social/server.py` | mock LinkedIn, X, Facebook, Instagram, Threads and Bluesky APIs (standard library only) |
| `evaluation/evaluate.py` | live evaluation, 22 gates in 3 phases |
| `evaluation/test-guardrails.js`, `fixture-live-run-2.json` | offline tests on real Claude responses |
| `docker-compose.yml`, `.env.example` | n8n, its database and the mock |
