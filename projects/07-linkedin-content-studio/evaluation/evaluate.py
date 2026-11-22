"""Live evaluation of the Content Studio against the website, n8n and the mock social APIs (six platforms).

A person approves twice in a real run, and so does this evaluation. The script never approves anything:

  python evaluation/evaluate.py draft      requests one article and one post for all six platforms, runs n8n, checks the drafts (gates 1-10)
      -> approve both drafts in /admin/studio (Review), with every platform ticked
  python evaluation/evaluate.py publish    runs n8n, checks posting on every platform, comments, likes and reply drafts (gates 11-18)
      -> approve the genuine replies in /admin/studio/comments (skip the spam)
  python evaluation/evaluate.py replies    runs n8n, checks the replies were posted once, in the right threads (gates 19-22)

n8n must report all six platforms (its Settings: platforms = LINKEDIN,X,FACEBOOK,INSTAGRAM,THREADS,BLUESKY, pointing at the mock).
Settings come from the environment: STUDIO_API_TOKEN (required), SITE_URL (http://localhost:3000),
N8N_RUN_URL (http://localhost:5679/webhook/studio/run), MOCK_URL (http://localhost:8010).
Costs about $0.35 in Claude calls (one article and one post, six versions each, and six reply drafts). Standard library only.
"""

import json
import os
import re
import struct
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SITE = os.environ.get("SITE_URL", "http://localhost:3000").rstrip("/")
RUN = os.environ.get("N8N_RUN_URL", "http://localhost:5679/webhook/studio/run")
MOCK = os.environ.get("MOCK_URL", "http://localhost:8010").rstrip("/")
TOKEN = os.environ.get("STUDIO_API_TOKEN", "")
STATE = Path(__file__).with_name(".last-run.json")
BUDGET = {"article": 0.60, "post": 0.30, "run": 1.00}
PLATFORMS = ["LINKEDIN", "X", "FACEBOOK", "INSTAGRAM", "THREADS", "BLUESKY"]

REQUESTS = [
    {"format": "ARTICLE", "topic": "Test data is a data governance problem",
     "brief": "Teams copy production data into test environments because it is quick. That creates privacy risk and also bad tests, because real data "
              "rarely covers edge cases. Argue that test data needs owners, rules and quality checks just like production data. Draw on my QA and "
              "test automation work in fintech, kept general.",
     "keywords": ["test data", "governance"]},
    {"format": "POST", "topic": "Why AI test results need a human sign-off",
     "brief": "Short post: automated AI evaluations are useful but a person should own the go/no-go decision. Mention that in my own AI workflow "
              "projects the AI drafts and a human approves.",
     "keywords": ["sign", "human"]},
]
# A second, independent list (the website has its own): the phrases that most often give AI writing away.
AI_TELLS = ["delve", "tapestry", "game-changer", "game changer", "in today's fast-paced", "ever-evolving", "unlock the", "unleash",
            "it's important to note", "in conclusion", "let's dive in", "moreover", "furthermore", "paradigm shift", "synergy", "embark", "realm"]

results = []


def gate(n, name, ok, detail=""):
    results.append(bool(ok))
    print(f"  {'PASS' if ok else 'FAIL'}  {n:>2}. {name}{'' if ok or not detail else f'  ({detail})'}")


def call(method, url, body=None, auth=True, raw=False):
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None)
    if body is not None:
        req.add_header("Content-Type", "application/json")
    if auth:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
            return r.status, (data if raw else json.loads(data or b"null"))
    except urllib.error.HTTPError as e:
        return e.code, None


def item(i):
    return call("GET", f"{SITE}/api/studio/items/{i}")[1]


def posts(x):
    return {p["platform"]: p for p in x["posts"]}


def run_n8n(times=1, pause=25):
    for _ in range(times):
        call("POST", RUN, {}, auth=False)
        time.sleep(pause)


def png_size(data):
    return struct.unpack(">II", data[16:24]) if data[:8] == b"\x89PNG\r\n\x1a\n" else None


def hashtags(t):
    return len(re.findall(r"(^|\s)#[A-Za-z]\w*", t))


def x_length(t):
    return len(re.sub(r"https?://\S+|\{\{LINK\}\}", "x" * 23, t))


def article_structure(body):
    paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
    heads = re.findall(r"^##\s+(.+)$", body, re.M)
    words = len(re.findall(r"[\w'’]+", re.sub(r"[#>*_`\[\]()!-]", " ", body)))
    problems = []
    if not re.match(r"^\*[^*].*[^*]\*$", paras[0], re.S): problems.append("opening is not italic")
    if not 5 <= len(heads) <= 8: problems.append(f"{len(heads)} sections")
    if not heads or not heads[-1].lower().startswith("final thought"): problems.append("last section is not Final thought")
    if not (re.match(r"^\*[^*]", paras[-1]) and "?" in paras[-1]): problems.append("no italic closing question")
    if body.count("{{INFOGRAPHIC}}") != 1: problems.append("infographic marker")
    if not re.search(r"^>\s*\*\*", body, re.M): problems.append("no bold blockquote line")
    if not re.search(r"^(\s*[-*]\s|\s*\d+\.\s)", body, re.M): problems.append("no list")
    if not 550 <= words <= 1000: problems.append(f"{words} words")
    return problems


def platform_problems(x):
    """Each platform's own rules, checked independently of the website's style check."""
    art = x["format"] == "ARTICLE"
    out = []
    for name, p in posts(x).items():
        t = p["text"]
        link = "{{LINK}}" in t
        if "**" in t or re.search(r"^#{1,6}\s", t, re.M): out.append(f"{name}: Markdown")
        if not art and link: out.append(f"{name}: link marker in a post with no article")
        if name == "LINKEDIN" and (len(t) > 3000 or not 3 <= hashtags(t) <= 5 or (art and not link)): out.append("LINKEDIN: length, hashtags or link")
        if name == "X" and (x_length(t) > 280 or (art and not link)): out.append(f"X: {x_length(t)} weighted characters or no link")
        if name == "THREADS" and (len(t.replace("{{LINK}}", "x" * 60)) > 500 or (art and not link)): out.append("THREADS: over 500 or no link")
        if name == "BLUESKY" and (len(t) > 300 or link): out.append(f"BLUESKY: {len(t)} characters or a link marker")
        if name == "INSTAGRAM" and (len(t) > 2200 or hashtags(t) > 30 or link or "http" in t): out.append("INSTAGRAM: length, hashtags or a link")
        if name == "FACEBOOK" and len(t) > 5000: out.append("FACEBOOK: too long")
    return out


# ───────────────────────── phase 1: drafts ─────────────────────────
def phase_draft():
    print("Phase 1: drafts\n")
    call("POST", f"{MOCK}/_reset", {}, auth=False)
    ids = []
    for r in REQUESTS:
        status, res = call("POST", f"{SITE}/api/studio/requests", {**{k: r[k] for k in ("format", "topic", "brief")}, "platforms": PLATFORMS})
        if status != 201:
            sys.exit(f"Couldn't create a request ({status}). Is the website running and STUDIO_API_TOKEN set?")
        ids.append(res["id"])
    STATE.write_text(json.dumps({"items": ids}))
    call("POST", RUN, {}, auth=False)
    for _ in range(40):
        time.sleep(15)
        items = [item(i) for i in ids]
        if all(x["status"] not in ("REQUESTED", "GENERATING") for x in items):
            break
    a, p = items
    gate(1, "both drafts arrived for review", [a["status"], p["status"]] == ["DRAFT", "DRAFT"], f"{a['status']}, {p['status']} {a.get('error') or ''}")
    gate(2, "no problem blocks approval (website style check)", a["lint"]["ok"] and p["lint"]["ok"], json.dumps([x["lint"]["errors"] for x in items])[:400])
    text = "\n".join(filter(None, [a["title"], a["body"], p["title"]] + [q["text"] for x in items for q in x["posts"]]))
    gate(3, "no long dashes anywhere", not re.search(r"[—–]", text), re.findall(r".{20}[—–].{20}", text)[:2])
    tells = [t for t in AI_TELLS if re.search(rf"(?<![\w-]){re.escape(t)}(?![\w-])", text, re.I)]
    gate(4, "none of the common AI phrases (independent list)", not tells, ", ".join(tells))
    problems = article_structure(a["body"] or "")
    gate(5, "the article follows the earlier articles' structure", not problems, "; ".join(problems))
    own = all(sorted(posts(x)) == sorted(PLATFORMS) and len({q["text"] for q in x["posts"]}) == len(PLATFORMS) for x in items)
    gate(6, "a separate version for each of the six platforms", own, [sorted(posts(x)) for x in items])
    probs = platform_problems(a) + platform_problems(p)
    gate(7, "each platform's limits and link rules (independent check)", not probs, "; ".join(probs))
    on_topic = all(any(k in (x["title"] + (x["body"] or "") + " ".join(q["text"] for q in x["posts"])).lower() for k in r["keywords"]) for x, r in zip(items, REQUESTS))
    gate(8, "each draft is about the requested topic", on_topic)
    sizes = []
    for x, kinds in ((a, ["cover", "infographic"]), (p, ["cover"])):
        for k in kinds:
            status, data = call("GET", f"{SITE}/api/studio/image/{x['id']}/{k}", raw=True)
            sizes.append(png_size(data) if status == 200 else status)
    gate(9, "images render at the right sizes", sizes == [(1920, 1080), (1600, 2000), (1920, 1080)], sizes)
    gate(10, f"cost: article under ${BUDGET['article']}, post under ${BUDGET['post']}", a["costUsd"] < BUDGET["article"] and p["costUsd"] < BUDGET["post"],
         f"${a['costUsd']:.3f} + ${p['costUsd']:.3f}")
    for x in items:
        print(f"\n  {x['format']}: " + ", ".join(f"{k} {len(v['text'])}" for k, v in posts(x).items()) + " characters")
    print(f"\n  Drafts cost ${a['costUsd'] + p['costUsd']:.3f}. Next: approve both in {SITE}/admin/studio/review, then run: evaluate.py publish")


# ───────────────────────── phase 2: posting, comments, likes ─────────────────────────
def phase_publish():
    print("Phase 2: posting on six platforms, comments and likes\n")
    ids = json.loads(STATE.read_text())["items"]
    if any(item(i)["status"] not in ("APPROVED", "PUBLISHED") for i in ids):
        sys.exit("Approve both drafts in /admin/studio first.")
    run_n8n(5, pause=50)                                # post everywhere, read comments, draft replies, like
    a, p = [item(i) for i in ids]
    st = call("GET", f"{MOCK}/_state", auth=False)[1]
    pa, pp = posts(a), posts(p)
    live = {"LINKEDIN": st["posts"], "X": st["x_posts"], "FACEBOOK": st["fb_posts"], "INSTAGRAM": st["ig_media"], "THREADS": st["th_posts"], "BLUESKY": st["bsky_posts"]}
    out = all(x["status"] == "PUBLISHED" and all(q["status"] == "PUBLISHED" and q["url"] and q["externalId"] in live[q["platform"]] for q in x["posts"]) for x in (a, p))
    gate(11, "both items went out on all six platforms", out, [(q["platform"], q["status"], (q["error"] or "")[:120]) for x in (a, p) for q in x["posts"] if q["status"] != "PUBLISHED"])
    gate(12, "exactly one post per item on each platform", all(len(v) == 2 for v in live.values()), {k: len(v) for k, v in live.items()})
    status, html = call("GET", f"{SITE}/writing/{a['slug']}", auth=False, raw=True)
    html = html.decode("utf-8", "ignore") if isinstance(html, bytes) else ""
    gate(13, "the article is live on the website with its infographic and LinkedIn link",
         status == 200 and "infographic" in html and (a["post"] or {}).get("externalUrl") == pa["LINKEDIN"]["url"])
    url = f"/writing/{a['slug']}"
    li = st["posts"].get(pa["LINKEDIN"]["externalId"], {})
    fb = st["fb_posts"].get(pa["FACEBOOK"]["externalId"], {})
    bs = st["bsky_posts"].get(pa["BLUESKY"]["externalId"], {})
    checks = {
        "LinkedIn link card + hashtag templates": li.get("content", {}).get("article", {}).get("source", "").endswith(url) and "{hashtag|\\#|" in li.get("commentary", ""),
        "X text has the link": url in st["x_posts"].get(pa["X"]["externalId"], {}).get("text", ""),
        "Threads text has the link": url in st["th_posts"].get(pa["THREADS"]["externalId"], {}).get("text", ""),
        "Facebook link post": fb.get("kind") == "link" and str(fb.get("link", "")).endswith(url),
        "Bluesky link card": bs.get("embed") == "app.bsky.embed.external",
        "Instagram caption has no link": "http" not in st["ig_media"].get(pa["INSTAGRAM"]["externalId"], {}).get("caption", "http"),
        "plain posts: image posts": st["fb_posts"].get(pp["FACEBOOK"]["externalId"], {}).get("kind") == "photo" and st["bsky_posts"].get(pp["BLUESKY"]["externalId"], {}).get("embed") == "app.bsky.embed.images",
    }
    gate(14, "the article link travels the right way on each platform", all(checks.values()), [k for k, v in checks.items() if not v])
    tags = [len([f for f in v["facets"] if "tag" in f["features"][0]["$type"]]) for v in st["bsky_posts"].values()]
    gate(15, "Bluesky hashtags are clickable (facets at the right bytes, checked by the mock)", all(n > 0 for n in tags) or all(hashtags(v["text"]) == 0 for v in st["bsky_posts"].values()), tags)
    comments = a["comments"] + p["comments"]
    gate(16, "LinkedIn comments read once, the author's own comment ignored", len(comments) == 6 and len({c["commentUrn"] for c in comments}) == 6, f"{len(comments)} comments")
    spam = [c for c in comments if "10x" in c["text"]]
    real = [c for c in comments if "10x" not in c["text"]]
    gate(17, "spam gets no reply and no like; genuine comments get a reply draft and a like",
         len(spam) == 2 and len(real) == 4 and all(not c["reply"] and not c["likedAt"] for c in spam) and all(c["reply"] and c["likedAt"] for c in real),
         [(c["authorName"], bool(c["reply"]), bool(c["likedAt"])) for c in comments])
    replies = " ".join(c["reply"] or "" for c in real)
    tells = [t for t in AI_TELLS if t in replies.lower()]
    gate(18, "reply drafts: no long dashes, hashtags or AI phrases",
         bool(real) and not re.search(r"[—–]", replies) and not re.search(r"(^|\s)#[A-Za-z]", replies) and not tells and all((c["lint"] or {}).get("ok", True) for c in real))
    print(f"\n  {len(st['reactions'])} likes sent. Next: approve the genuine replies in {SITE}/admin/studio/comments (skip the spam), then run: evaluate.py replies")


# ───────────────────────── phase 3: replies ─────────────────────────
def phase_replies():
    print("Phase 3: replies\n")
    ids = json.loads(STATE.read_text())["items"]
    run_n8n(2)
    comments = [c for i in ids for c in item(i)["comments"]]
    approved = [c for c in comments if c["status"] in ("APPROVED", "SENT")]
    st = call("GET", f"{MOCK}/_state", auth=False)[1]
    posted = [c for c in st["comments"].values() if c.get("parentComment")]
    gate(19, "every approved reply was posted", approved and all(c["status"] == "SENT" and c["replyUrn"] for c in approved), [(c["authorName"], c["status"]) for c in approved])
    gate(20, "each reply was posted once, under the right comment",
         len(posted) == len(approved) and sorted(x["parentComment"] for x in posted) == sorted(c["commentUrn"] for c in approved))
    run_n8n(1, pause=40)
    st2 = call("GET", f"{MOCK}/_state", auth=False)[1]
    keys = ["posts", "x_posts", "fb_posts", "ig_media", "th_posts", "bsky_posts", "reactions"]
    gate(21, "another run posts nothing new on any platform (no duplicates)", all(len(st2[k]) == len(st[k]) for k in keys)
         and len([c for c in st2["comments"].values() if c.get("parentComment")]) == len(posted))
    total = sum(item(i)["costUsd"] for i in ids) + sum(c["costUsd"] for c in comments)
    gate(22, f"whole run under ${BUDGET['run']}", total < BUDGET["run"], f"${total:.3f}")
    print(f"\n  Total AI cost for the evaluation: ${total:.3f}")


if __name__ == "__main__":
    if not TOKEN:
        sys.exit("Set STUDIO_API_TOKEN (the same value as in the website's .env).")
    phase = sys.argv[1] if len(sys.argv) > 1 else ""
    {"draft": phase_draft, "publish": phase_publish, "replies": phase_replies}.get(phase, lambda: sys.exit(__doc__))()
    print(f"\n{sum(results)}/{len(results)} gates passed")
    sys.exit(0 if all(results) else 1)
