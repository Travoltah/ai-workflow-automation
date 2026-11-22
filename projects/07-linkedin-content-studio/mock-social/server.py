"""Mock social media APIs for testing the Content Studio without touching real accounts.

Implements the calls the workflow makes, and checks them the way each platform does:

LinkedIn (at the root)
  GET  /v2/userinfo                                   who the token belongs to
  POST /rest/images?action=initializeUpload           returns an upload URL and an image URN
  PUT  /upload/<n>                                    the image bytes (must be a PNG or JPEG)
  POST /rest/posts                                    creates a post; 201 + x-restli-id ("little text" must be escaped)
  GET  /rest/socialActions/<post urn>/comments        comments on a post
  POST /rest/socialActions/<comment urn>/comments     a reply (nested comment)
  POST /rest/reactions?actor=<urn>                    a like; 409 if already liked
  Every /rest call needs the LinkedIn-Version and X-Restli-Protocol-Version: 2.0.0 headers and a bearer token.
  A new post gets four comments: two genuine, one spam, and one by the author (which the workflow must skip).
X          /x/2/media/upload (multipart), /x/2/tweets (280 characters, every link counts as 23)
Facebook   /facebook/<v>/<page id>/photos (downloads the image), /facebook/<v>/<page id>/feed (link post)
Instagram  /instagram/<v>/<ig user>/media (downloads the image: JPEG only), /media_publish, GET /<media id>?fields=permalink
Threads    /threads/v1.0/<user>/threads, /threads_publish (refuses a container younger than 5 s), GET /<id>?fields=permalink
Bluesky    /bluesky/xrpc/com.atproto.server.createSession, repo.uploadBlob (max 1,000,000 bytes), repo.createRecord
           (300 graphemes; facets must point at the right UTF-8 bytes; the embedded blob must have been uploaded)

Images handed over by URL are downloaded, as the real platforms do. SITE_REWRITE maps the website's public address to
one this container can reach (e.g. http://localhost:3000 -> http://host.docker.internal:3000).

Test helpers: GET /_log (every request), GET /_state, POST /_reset.  Standard library only.
"""

import json
import os
import re
import time
import unicodedata
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

PUBLIC_URL = os.environ.get("PUBLIC_URL", "http://localhost:8010").rstrip("/")
SITE_REWRITE = [p.split("=>", 1) for p in os.environ.get("SITE_REWRITE", "http://localhost:3000=>http://host.docker.internal:3000").split(",") if "=>" in p]
ME = "urn:li:person:mockAuthor01"
RESERVED = set("|{}@[]()<>#\\*_~")
FB_PAGE = os.environ.get("FACEBOOK_PAGE_ID", "1000001")
IG_USER = os.environ.get("INSTAGRAM_USER_ID", "17840000000000001")
THREADS_USER = os.environ.get("THREADS_USER_ID", "25000000000000001")
BSKY_HANDLE, BSKY_PASSWORD, BSKY_DID = "mock.bsky.social", "mock-app-password", "did:plc:mockauthor01"


def fresh_state():
    # IDs keep growing across resets (like real IDs, they are never reused)
    return {
        "n": int(time.time() * 10) % 10**9 * 100, "images": {}, "posts": {}, "comments": {}, "reactions": set(), "log": [],
        "x_media": {}, "x_posts": {}, "fb_posts": {}, "ig_containers": {}, "ig_media": {}, "th_containers": {}, "th_posts": {},
        "bsky_sessions": {}, "bsky_blobs": {}, "bsky_posts": {},
    }


S = fresh_state()

SEED_COMMENTS = [
    ("urn:li:person:p1", "Rudo", "Moyo", "We hit exactly this last quarter. The model looked fine in testing, then a source system changed a date format and nobody noticed for three weeks. How do you get business teams to own the data checks instead of IT?"),
    ("urn:li:person:p2", "Daniel", "Okafor", "Useful framing. I'd add that lineage is usually the first thing to go when teams are under delivery pressure."),
    ("urn:li:person:p3", "Growth", "Hacks", "Great post!! I help professionals get 10x more followers in 30 days. DM me 'GROW' for my free guide."),
    (ME, "Mock", "Author", "Thanks all for reading. I'll reply to comments today."),
]


def next_id():
    S["n"] += 1
    return S["n"]


def unescaped_reserved(text):
    """Returns the first reserved character not escaped with a backslash (hashtag templates are allowed)."""
    stripped = re.sub(r"\{hashtag\|\\#\|[A-Za-z0-9_]+\}", "", text)
    i = 0
    while i < len(stripped):
        ch = stripped[i]
        if ch == "\\" and i + 1 < len(stripped):
            i += 2
            continue
        if ch in RESERVED:
            return ch
        i += 1
    return None


def fetch_image(url):
    """Downloads an image the way the platforms do. Returns (bytes, None) or (None, reason)."""
    if not str(url).startswith("http"):
        return None, "image URL must be an absolute http(s) URL"
    for public, local in SITE_REWRITE:
        if url.startswith(public):
            url = local + url[len(public):]
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            return r.read(), None
    except Exception as e:  # noqa: BLE001
        return None, f"could not download the image ({e})"


def x_length(text):
    return len(re.sub(r"https?://\S+", "x" * 23, text))


def graphemes(text):
    """Close enough to Bluesky's grapheme count: combining marks, variation selectors and skin tones don't count."""
    return sum(1 for ch in text if not (unicodedata.combining(ch) or 0xFE00 <= ord(ch) <= 0xFE0F or 0x1F3FB <= ord(ch) <= 0x1F3FF or ord(ch) == 0x200D))


def parse_multipart(body, content_type):
    m = re.search(r"boundary=(?:\"([^\"]+)\"|([^;]+))", content_type or "")
    if not m:
        return {}
    boundary = (m.group(1) or m.group(2)).strip().encode()
    parts = {}
    for chunk in body.split(b"--" + boundary):
        if b"\r\n\r\n" not in chunk:
            continue
        head, _, data = chunk.partition(b"\r\n\r\n")
        name = re.search(rb'name="([^"]+)"', head)
        if name:
            parts[name.group(1).decode()] = data[:-2] if data.endswith(b"\r\n") else data
    return parts


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, status, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else b""
        self.send_response(status)
        if body is not None:
            self.send_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        note = ""
        if isinstance(body, dict):
            err = body.get("error")
            note = (err.get("message") if isinstance(err, dict) else None) or body.get("message") or body.get("detail") or ""
        S["log"].append({"at": time.time(), "method": self.command, "path": self.path, "status": status, "note": note})

    def _raw(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _json(self, raw=None):
        try:
            return json.loads((self._raw() if raw is None else raw) or b"{}")
        except json.JSONDecodeError:
            return None

    def _bearer(self):
        a = self.headers.get("Authorization") or ""
        return a[7:] if a.startswith("Bearer ") else None

    def _graph_error(self, status, message, code=100):
        return self._send(status, {"error": {"message": message, "type": "OAuthException", "code": code}})

    def _rest_ok(self):
        if not self._bearer():
            self._send(401, {"message": "Missing bearer token", "status": 401})
            return False
        if not re.fullmatch(r"\d{6}", self.headers.get("LinkedIn-Version") or ""):
            self._send(426, {"message": "LinkedIn-Version header (YYYYMM) is required", "status": 426})
            return False
        if self.headers.get("X-Restli-Protocol-Version") != "2.0.0":
            self._send(400, {"message": "X-Restli-Protocol-Version: 2.0.0 is required", "status": 400})
            return False
        return True

    # ───────────── GET ─────────────
    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/_log":
            return self._send(200, S["log"])
        if u.path == "/_state":
            return self._send(200, {
                "posts": S["posts"], "comments": S["comments"], "reactions": sorted(S["reactions"]),
                "images": {k: {kk: vv for kk, vv in v.items() if kk != "bytes"} for k, v in S["images"].items()},
                "x_posts": S["x_posts"], "fb_posts": S["fb_posts"], "ig_media": S["ig_media"], "th_posts": S["th_posts"], "bsky_posts": S["bsky_posts"],
            })
        if u.path == "/v2/userinfo":
            if not self._bearer():
                return self._send(401, {"message": "Missing bearer token"})
            return self._send(200, {"sub": ME.rsplit(":", 1)[1], "name": "Mock Author", "given_name": "Mock", "family_name": "Author"})
        m = re.fullmatch(r"/rest/socialActions/([^/]+)/comments", u.path)
        if m:
            if not self._rest_ok():
                return
            target = unquote(m.group(1))
            els = [c for c in S["comments"].values() if c["object"] == target]
            return self._send(200, {"elements": els, "paging": {"count": len(els), "start": 0}})
        m = re.fullmatch(r"/instagram/v\d+\.\d+/(\d+)", u.path)
        if m:
            if not self._bearer():
                return self._graph_error(401, "Invalid OAuth access token", 190)
            media = S["ig_media"].get(m.group(1))
            if not media:
                return self._graph_error(400, f"Media {m.group(1)} does not exist")
            return self._send(200, {"id": m.group(1), "permalink": media["permalink"]} if "permalink" in q.get("fields", [""])[0] else {"id": m.group(1)})
        m = re.fullmatch(r"/threads/v1\.0/(\d+)", u.path)
        if m:
            if not self._bearer():
                return self._graph_error(401, "Invalid OAuth access token", 190)
            post = S["th_posts"].get(m.group(1))
            if not post:
                return self._graph_error(400, f"Post {m.group(1)} does not exist")
            return self._send(200, {"id": m.group(1), "permalink": post["permalink"]})
        self._send(404, {"message": f"No route {u.path}"})

    # ───────────── PUT (LinkedIn image bytes) ─────────────
    def do_PUT(self):
        m = re.fullmatch(r"/upload/(\d+)", urlparse(self.path).path)
        if not m:
            return self._send(404, {"message": "No such upload"})
        if not self._bearer():
            return self._send(401, {"message": "Missing bearer token"})
        data = self._raw()
        img = next((v for v in S["images"].values() if v["upload"] == m.group(1)), None)
        if not img:
            return self._send(404, {"message": "Unknown upload"})
        if not (data.startswith(b"\x89PNG") or data.startswith(b"\xff\xd8")):
            return self._send(400, {"message": "Not a PNG or JPEG"})
        img.update(uploaded=True, size=len(data))
        self._send(201)

    # ───────────── POST ─────────────
    def do_POST(self):
        u = urlparse(self.path)
        if u.path == "/_reset":
            S.clear()
            S.update(fresh_state())
            return self._send(200, {"ok": True})
        if u.path.startswith("/x/"):
            return self.x_post(u)
        if u.path.startswith("/facebook/"):
            return self.facebook_post(u)
        if u.path.startswith("/instagram/"):
            return self.instagram_post(u)
        if u.path.startswith("/threads/"):
            return self.threads_post(u)
        if u.path.startswith("/bluesky/"):
            return self.bluesky_post(u)
        return self.linkedin_post(u)

    # ── LinkedIn ──
    def linkedin_post(self, u):
        q = parse_qs(u.query)
        if not self._rest_ok():
            return
        body = self._json()
        if body is None:
            return self._send(400, {"message": "Body is not JSON"})

        if u.path == "/rest/images" and q.get("action") == ["initializeUpload"]:
            owner = (body.get("initializeUploadRequest") or {}).get("owner")
            if owner != ME:
                return self._send(403, {"message": f"Owner must be the token's member ({ME})"})
            n = next_id()
            urn = f"urn:li:image:D{n:04d}"
            S["images"][urn] = {"upload": str(n), "uploaded": False}
            return self._send(200, {"value": {"uploadUrlExpiresAt": int(time.time() * 1000) + 3600_000, "uploadUrl": f"{PUBLIC_URL}/upload/{n}", "image": urn}})

        if u.path == "/rest/posts":
            problems = []
            if body.get("author") != ME:
                problems.append("author must be the token's member")
            text = body.get("commentary") or ""
            bad = unescaped_reserved(text)
            if not text.strip():
                problems.append("commentary is empty")
            if bad:
                problems.append(f"commentary has an unescaped reserved character '{bad}'")
            if len(text) > 3000:
                problems.append("commentary is over 3000 characters")
            if body.get("lifecycleState") != "PUBLISHED" or body.get("visibility") not in ("PUBLIC", "CONNECTIONS"):
                problems.append("lifecycleState/visibility missing")
            content = body.get("content") or {}
            image = (content.get("article") or {}).get("thumbnail") or (content.get("media") or {}).get("id")
            if not image or not S["images"].get(image, {}).get("uploaded"):
                problems.append("content image was not uploaded")
            if "article" in content and not str(content["article"].get("source", "")).startswith("http"):
                problems.append("article.source must be a URL")
            if problems:
                return self._send(422, {"message": "; ".join(problems), "status": 422})
            urn = f"urn:li:share:{7300000000000000000 + next_id()}"
            S["posts"][urn] = {"commentary": text, "content": content, "created": time.time()}
            for actor, first, last, msg in SEED_COMMENTS:
                cid = str(7300000000000000000 + next_id())
                curn = f"urn:li:comment:({urn},{cid})"
                S["comments"][curn] = {
                    "id": cid, "commentUrn": curn, "object": urn, "actor": actor, "message": {"text": msg},
                    "created": {"time": int(time.time() * 1000)}, "actor~": {"localizedFirstName": first, "localizedLastName": last},
                }
            return self._send(201, None, {"x-restli-id": urn})

        m = re.fullmatch(r"/rest/socialActions/([^/]+)/comments", u.path)
        if m:
            parent = unquote(m.group(1))
            if parent not in S["comments"]:
                return self._send(404, {"message": f"No comment {parent}"})
            if body.get("actor") != ME:
                return self._send(403, {"message": "actor must be the token's member"})
            if body.get("parentComment") != parent:
                return self._send(400, {"message": "parentComment must match the comment in the URL"})
            if body.get("object") != S["comments"][parent]["object"]:
                return self._send(400, {"message": "object must be the post the comment is on"})
            text = ((body.get("message") or {}).get("text") or "").strip()
            if not text or len(text) > 1250:
                return self._send(400, {"message": "message.text must be 1-1250 characters"})
            cid = str(7300000000000000000 + next_id())
            curn = f"urn:li:comment:({S['comments'][parent]['object']},{cid})"
            S["comments"][curn] = {"id": cid, "commentUrn": curn, "object": S["comments"][parent]["object"], "actor": ME, "parentComment": parent, "message": {"text": text}, "created": {"time": int(time.time() * 1000)}}
            return self._send(201, {"commentUrn": curn, "id": cid}, {"x-restli-id": quote(curn)})

        if u.path == "/rest/reactions":
            actor = (q.get("actor") or [""])[0]
            if actor != ME:
                return self._send(403, {"message": "actor must be the token's member"})
            root = body.get("root")
            if root not in S["comments"]:
                return self._send(404, {"message": f"No comment {root}"})
            if body.get("reactionType") != "LIKE":
                return self._send(400, {"message": "reactionType LIKE expected"})
            key = f"{actor}|{root}"
            if key in S["reactions"]:
                return self._send(409, {"message": "Already reacted"})
            S["reactions"].add(key)
            return self._send(201, {"root": root, "reactionType": "LIKE"})

        self._send(404, {"message": f"No route {u.path}"})

    # ── X ──
    def x_post(self, u):
        if not self._bearer():
            return self._send(401, {"title": "Unauthorized", "detail": "Missing bearer token", "status": 401})
        raw = self._raw()
        if u.path == "/x/2/media/upload":
            parts = parse_multipart(raw, self.headers.get("Content-Type"))
            media = parts.get("media", b"")
            if not (media.startswith(b"\x89PNG") or media.startswith(b"\xff\xd8")):
                return self._send(400, {"title": "Invalid Request", "detail": "media must be a PNG or JPEG file sent as multipart form data"})
            if parts.get("media_category", b"").decode() != "tweet_image":
                return self._send(400, {"title": "Invalid Request", "detail": "media_category must be tweet_image"})
            mid = str(1900000000000000000 + next_id())
            S["x_media"][mid] = {"size": len(media)}
            return self._send(200, {"data": {"id": mid, "media_key": f"3_{mid}", "size": len(media)}})
        if u.path == "/x/2/tweets":
            body = self._json(raw)
            if not isinstance(body, dict):
                return self._send(400, {"title": "Invalid Request", "detail": "Body is not JSON"})
            text = body.get("text") or ""
            if not text.strip():
                return self._send(400, {"title": "Invalid Request", "detail": "text is empty"})
            if x_length(text) > 280:
                return self._send(403, {"title": "Forbidden", "detail": f"Your Tweet text is too long ({x_length(text)} weighted characters; 280 allowed)."})
            ids = (body.get("media") or {}).get("media_ids") or []
            if not ids or any(i not in S["x_media"] for i in ids):
                return self._send(400, {"title": "Invalid Request", "detail": "media_ids must be uploaded media"})
            tid = str(1900000000000000000 + next_id())
            S["x_posts"][tid] = {"text": text, "media_ids": ids, "created": time.time()}
            return self._send(201, {"data": {"id": tid, "text": text, "edit_history_tweet_ids": [tid]}})
        return self._send(404, {"title": "Not Found", "detail": f"No route {u.path}"})

    # ── Facebook Page ──
    def facebook_post(self, u):
        m = re.fullmatch(r"/facebook/(v\d+\.\d+)/([^/]+)/(photos|feed)", u.path)
        if not m:
            return self._graph_error(400, f"Unknown path components: {u.path}", 2500)
        if not self._bearer():
            return self._graph_error(401, "An active access token must be used", 2500)
        if m.group(2) != FB_PAGE:
            return self._graph_error(400, f"Unsupported post request. Object with ID '{m.group(2)}' does not exist", 100)
        body = self._json()
        if not isinstance(body, dict):
            return self._graph_error(400, "Body is not JSON")
        pid = f"{FB_PAGE}_{8000000000000000 + next_id()}"
        if m.group(3) == "photos":
            data, err = fetch_image(body.get("url", ""))
            if err or not (data.startswith(b"\x89PNG") or data.startswith(b"\xff\xd8")):
                return self._graph_error(400, f"Invalid parameter: url ({err or 'not an image'})", 324)
            photo = str(9000000000000000 + next_id())
            S["fb_posts"][pid] = {"kind": "photo", "caption": body.get("caption") or body.get("message") or "", "image_bytes": len(data)}
            return self._send(200, {"id": photo, "post_id": pid})
        if not str(body.get("link", "")).startswith("http") and not (body.get("message") or "").strip():
            return self._graph_error(400, "A link or a message is required")
        S["fb_posts"][pid] = {"kind": "link", "message": body.get("message") or "", "link": body.get("link")}
        return self._send(200, {"id": pid})

    # ── Instagram ──
    def instagram_post(self, u):
        m = re.fullmatch(r"/instagram/(v\d+\.\d+)/([^/]+)/(media|media_publish)", u.path)
        if not m:
            return self._graph_error(400, f"Unknown path components: {u.path}", 2500)
        if not self._bearer():
            return self._graph_error(401, "Invalid OAuth access token", 190)
        if m.group(2) != IG_USER:
            return self._graph_error(400, f"Object with ID '{m.group(2)}' does not exist", 100)
        body = self._json()
        if not isinstance(body, dict):
            return self._graph_error(400, "Body is not JSON")
        if m.group(3) == "media":
            caption = body.get("caption") or ""
            if len(caption) > 2200:
                return self._graph_error(400, "The caption is too long (2,200 characters at most)")
            if len(re.findall(r"(?:^|\s)#\w+", caption)) > 30:
                return self._graph_error(400, "The caption has more than 30 hashtags")
            data, err = fetch_image(body.get("image_url", ""))
            if err:
                return self._graph_error(400, f"Media download has failed: {err}", 9004)
            if not data.startswith(b"\xff\xd8"):
                return self._graph_error(400, "Only photo or video can be accepted as media type. The image format is not supported: only JPEG", 9004)
            cid = str(17900000000000000 + next_id())
            S["ig_containers"][cid] = {"caption": caption, "image_bytes": len(data), "published": False}
            return self._send(200, {"id": cid})
        cid = str(body.get("creation_id") or "")
        c = S["ig_containers"].get(cid)
        if not c:
            return self._graph_error(400, f"The media container {cid} does not exist", 9007)
        if c["published"]:
            return self._graph_error(400, "The media has already been published", 9007)
        c["published"] = True
        mid = str(17950000000000000 + next_id())
        S["ig_media"][mid] = {"caption": c["caption"], "permalink": f"https://www.instagram.com/p/MOCK{mid[-6:]}/"}
        return self._send(200, {"id": mid})

    # ── Threads ──
    def threads_post(self, u):
        m = re.fullmatch(r"/threads/v1\.0/([^/]+)/(threads|threads_publish)", u.path)
        if not m:
            return self._graph_error(400, f"Unknown path components: {u.path}", 2500)
        if not self._bearer():
            return self._graph_error(401, "Invalid OAuth access token", 190)
        if m.group(1) not in ("me", THREADS_USER):
            return self._graph_error(400, f"Object with ID '{m.group(1)}' does not exist", 100)
        body = self._json()
        if not isinstance(body, dict):
            return self._graph_error(400, "Body is not JSON")
        if m.group(2) == "threads":
            text = body.get("text") or ""
            if len(text) > 500:
                return self._graph_error(400, f"The text is {len(text)} characters; Threads allows 500")
            if body.get("media_type") != "IMAGE":
                return self._graph_error(400, "media_type must be IMAGE for an image post")
            data, err = fetch_image(body.get("image_url", ""))
            if err or not (data.startswith(b"\x89PNG") or data.startswith(b"\xff\xd8")):
                return self._graph_error(400, f"Media download has failed: {err or 'not a PNG or JPEG'}")
            cid = str(18000000000000000 + next_id())
            S["th_containers"][cid] = {"text": text, "created": time.time(), "published": False}
            return self._send(200, {"id": cid})
        cid = str(body.get("creation_id") or "")
        c = S["th_containers"].get(cid)
        if not c:
            return self._graph_error(400, f"The media container {cid} does not exist")
        if time.time() - c["created"] < 5:
            return self._graph_error(400, "The media is not ready to be published. Please wait a moment.", 24)
        if c["published"]:
            return self._graph_error(400, "The media has already been published")
        c["published"] = True
        tid = str(18050000000000000 + next_id())
        S["th_posts"][tid] = {"text": c["text"], "permalink": f"https://www.threads.net/@mock.author/post/MOCK{tid[-6:]}"}
        return self._send(200, {"id": tid})

    # ── Bluesky ──
    def bluesky_post(self, u):
        raw = self._raw()
        if u.path == "/bluesky/xrpc/com.atproto.server.createSession":
            body = self._json(raw)
            if not isinstance(body, dict) or body.get("identifier") != BSKY_HANDLE or body.get("password") != BSKY_PASSWORD:
                return self._send(401, {"error": "AuthenticationRequired", "message": "Invalid identifier or password"})
            token = f"jwt-{next_id()}"
            S["bsky_sessions"][token] = BSKY_DID
            return self._send(200, {"accessJwt": token, "refreshJwt": f"r{token}", "handle": BSKY_HANDLE, "did": BSKY_DID})
        did = S["bsky_sessions"].get(self._bearer() or "")
        if not did:
            return self._send(401, {"error": "AuthMissing", "message": "Authentication Required"})
        if u.path == "/bluesky/xrpc/com.atproto.repo.uploadBlob":
            ctype = self.headers.get("Content-Type") or ""
            if not ctype.startswith("image/"):
                return self._send(400, {"error": "InvalidRequest", "message": "Content-Type must be an image type"})
            if len(raw) > 1_000_000:
                return self._send(400, {"error": "BlobTooLarge", "message": f"{len(raw)} bytes; the limit is 1,000,000"})
            if not (raw.startswith(b"\x89PNG") or raw.startswith(b"\xff\xd8")):
                return self._send(400, {"error": "InvalidRequest", "message": "Not a PNG or JPEG"})
            link = f"bafkreimock{next_id()}"
            S["bsky_blobs"][link] = len(raw)
            return self._send(200, {"blob": {"$type": "blob", "ref": {"$link": link}, "mimeType": ctype, "size": len(raw)}})
        if u.path == "/bluesky/xrpc/com.atproto.repo.createRecord":
            body = self._json(raw)
            if not isinstance(body, dict):
                return self._send(400, {"error": "InvalidRequest", "message": "Body is not JSON"})
            rec = body.get("record") or {}
            problems = []
            if body.get("repo") != did:
                problems.append("repo must be the signed-in account")
            if body.get("collection") != "app.bsky.feed.post" or rec.get("$type") != "app.bsky.feed.post":
                problems.append("collection and record.$type must be app.bsky.feed.post")
            text = rec.get("text") or ""
            if graphemes(text) > 300:
                problems.append(f"text is {graphemes(text)} graphemes; 300 allowed")
            if not rec.get("createdAt"):
                problems.append("createdAt is required")
            tb = text.encode("utf-8")
            for f in rec.get("facets") or []:
                i = f.get("index") or {}
                span = tb[i.get("byteStart", 0):i.get("byteEnd", 0)].decode("utf-8", "replace")
                for feat in f.get("features") or []:
                    if feat.get("$type") == "app.bsky.richtext.facet#tag" and span != "#" + feat.get("tag", ""):
                        problems.append(f"tag facet points at '{span}', not '#{feat.get('tag')}'")
                    if feat.get("$type") == "app.bsky.richtext.facet#link" and span != feat.get("uri"):
                        problems.append(f"link facet points at '{span}', not '{feat.get('uri')}'")
            embed = rec.get("embed") or {}
            blob = (embed.get("external") or {}).get("thumb") if embed.get("$type") == "app.bsky.embed.external" else ((embed.get("images") or [{}])[0].get("image") if embed.get("$type") == "app.bsky.embed.images" else None)
            if embed and not (blob and (blob.get("ref") or {}).get("$link") in S["bsky_blobs"]):
                problems.append("the embedded image was not uploaded")
            if embed.get("$type") == "app.bsky.embed.external" and not str((embed.get("external") or {}).get("uri", "")).startswith("http"):
                problems.append("external.uri must be a URL")
            if problems:
                return self._send(400, {"error": "InvalidRequest", "message": "; ".join(problems)})
            rkey = f"3mock{next_id()}"
            uri = f"at://{did}/app.bsky.feed.post/{rkey}"
            S["bsky_posts"][uri] = {"text": text, "facets": rec.get("facets") or [], "embed": embed.get("$type")}
            return self._send(200, {"uri": uri, "cid": f"bafyreimock{rkey}"})
        return self._send(404, {"error": "MethodNotImplemented", "message": f"No route {u.path}"})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    print(f"mock social APIs on :{port} (public URL {PUBLIC_URL})", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
