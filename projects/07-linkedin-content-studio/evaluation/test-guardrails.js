// Offline tests for the workflow's code nodes, using real Claude responses. No API calls, no social platforms.
//
// Replays evaluation/fixture-live-run-2.json (the drafts for six platforms, reply drafts and posting jobs from the
// live evaluation) through the Code nodes, and checks the request building against the rules each platform enforces.
//
//   node evaluation/test-guardrails.js

const fs = require('fs');
const path = require('path');

const fixture = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixture-live-run-2.json'), 'utf8'));
const src = (f) => fs.readFileSync(path.join(__dirname, '..', 'workflows', 'code', f), 'utf8');
const clone = (x) => JSON.parse(JSON.stringify(x));

// A minimal stand-in for n8n's $('Node') / $input / $json.
const nodeRef = (json, all) => ({ first: () => ({ json: json ?? (all && all[0]) }), all: () => (all || [json]).map((j) => ({ json: j })), item: { json }, isExecuted: json !== undefined || !!all });
function run(file, { nodes = {}, json, input } = {}) {
  const $ = (name) => {
    if (!(name in nodes)) return { isExecuted: false, first: () => { throw new Error(`no ${name}`); }, item: { json: undefined } };
    return nodes[name];
  };
  const $input = { all: () => (input || []).map((j) => ({ json: j })) };
  const out = new Function('$', '$input', '$json', src(file))($, $input, json);
  return Array.isArray(out) ? out.map((o) => o.json) : out.json;
}

let failed = 0;
const expect = (name, got, want) => {
  const pass = JSON.stringify(got) === JSON.stringify(want);
  if (!pass) failed++;
  console.log(`${pass ? 'PASS' : 'FAIL'}  ${name}${pass ? '' : `  (got ${JSON.stringify(got)}, expected ${JSON.stringify(want)})`}`);
};

const SIX = ['LINKEDIN', 'X', 'FACEBOOK', 'INSTAGRAM', 'THREADS', 'BLUESKY'];
const settings = nodeRef({ ...fixture.settings, siteUrl: 'http://host.docker.internal:3000' });
const checkIn = nodeRef({ context: { platforms: fixture.platforms, author: fixture.author } });
const draftOf = (format) => fixture.drafts.find((d) => d.request.format === format);
const readDraft = (d, response) => run('2-read-draft.js', { nodes: { Settings: settings, 'Build draft request': nodeRef(d.request) }, json: response ?? d.response });
const withAnswer = (d, mutate) => {
  const r = clone(d.response);
  const block = r.content.find((b) => b.type === 'text');
  const a = JSON.parse(block.text); mutate(a); block.text = JSON.stringify(a);
  return r;
};
const text = (draft, p) => draft.posts.find((x) => x.platform === p).text;

// ── Build draft request ──
const req = run('1-build-draft-request.js', { nodes: { Settings: settings, 'Check in': checkIn }, json: { id: 'r', format: 'ARTICLE', topic: 'T', brief: '', platforms: ['X', 'BLUESKY'] } });
expect('draft request: the schema asks for exactly the platforms requested', req.anthropicRequest.output_config.format.schema.properties.posts.required, ['X', 'BLUESKY']);
expect("draft request: each platform's own rules are in the prompt", [/- X: /.test(req.anthropicRequest.system), /- Bluesky: /.test(req.anthropicRequest.system), /- LinkedIn: /.test(req.anthropicRequest.system)], [true, true, false]);
const req0 = run('1-build-draft-request.js', { nodes: { Settings: settings, 'Check in': checkIn }, json: { id: 'r', format: 'POST', topic: 'T', brief: '' } });
expect('draft request: no platforms given means LinkedIn', req0.platforms, ['LINKEDIN']);

// ── Read draft ──
const A = draftOf('ARTICLE');
const P = draftOf('POST');
const art = readDraft(A);
expect('article: parsed, not failed', art.failed, false);
expect('article: a text for each of the six platforms', art.draft.posts.map((p) => p.platform), SIX);
expect('article: body keeps the {{INFOGRAPHIC}} marker once', (art.draft.body.match(/\{\{INFOGRAPHIC\}\}/g) || []).length, 1);
expect('article: {{LINK}} where the link goes in the text (LinkedIn, X, Threads)', ['LINKEDIN', 'X', 'THREADS'].map((p) => text(art.draft, p).includes('{{LINK}}')), [true, true, true]);
expect('article: no link in the Instagram caption, none in the Bluesky text', [/\{\{LINK\}\}|https?:/.test(text(art.draft, 'INSTAGRAM')), text(art.draft, 'BLUESKY').includes('{{LINK}}')], [false, false]);
expect('article: X fits in 280 (a link counts as 23), Bluesky in 300', [text(art.draft, 'X').replace('{{LINK}}', 'x'.repeat(23)).length <= 280, [...text(art.draft, 'BLUESKY')].length <= 300], [true, true]);
expect('article: slug is URL-safe', /^[a-z0-9-]+$/.test(art.draft.slug), true);
expect('article: infographic has 4 + 4 items and 5 cards', [art.draft.infographicSpec.bad.items.length, art.draft.infographicSpec.good.items.length, art.draft.infographicSpec.cards.length], [4, 4, 5]);
expect('article: cost is counted', art.cost > 0, true);
const post = readDraft(P);
expect('post: no article body or infographic, no link marker anywhere', [post.draft.body, post.draft.infographicSpec, post.draft.posts.some((p) => p.text.includes('{{LINK}}'))], [null, null, false]);
const missing = readDraft(A, withAnswer(A, (a) => { delete a.posts.THREADS; }));
expect('a platform Claude left out comes back empty (the style check then blocks it)', text(missing.draft, 'THREADS'), '');

const err = readDraft(A, { error: { message: 'overloaded' } });
expect('a failed call is reported, never stored as a draft', [err.failed, !!err.draft, err.error.includes('overloaded')], [true, false, true]);
const cut = readDraft(A, { ...clone(A.response), stop_reason: 'max_tokens' });
expect('a cut-off answer is reported, and its tokens still costed', [cut.failed, cut.cost > 0], [true, true]);
const bad = readDraft(A, { ...clone(A.response), content: [{ type: 'text', text: '{not json' }] });
expect('invalid JSON is reported', bad.failed, true);
const twoItems = readDraft(A, withAnswer(A, (a) => { a.cover.visual = { type: 'flow', center: '', base: '', items: [{ label: 'One', note: '' }, { label: 'Two', note: '' }], chips: [] }; }));
expect('a 2-step "flow" becomes a venn instead of an invalid layout', twoItems.draft.coverSpec.visual.type, 'venn');

// ── Fix needed? / fix request / read fix / ready to submit ──
const fixNeeded = (lint, d = art) => run('3-fix-needed.js', { nodes: { 'Read draft': nodeRef(d) }, json: lint });
expect('clean draft: no fix pass', fixNeeded({ ok: true, errors: [], warnings: [] }).needsFix, false);
const needs = fixNeeded({ ok: false, errors: [{ code: 'too_long', message: '301 characters; X allows 280.', part: 'X' }] });
expect('style errors: one fix pass', needs.needsFix, true);
expect('a failed draft is never sent for fixing', fixNeeded({ ok: false, errors: [{ code: 'dash' }] }, err).needsFix, false);
const fixReq = run('4-build-fix-request.js', { nodes: { Settings: settings, 'Check in': checkIn }, json: needs });
expect('fix request: names the platform and asks for every post back', [fixReq.anthropicRequest.messages[0].content.includes('[X post]'), fixReq.anthropicRequest.output_config.format.schema.properties.posts.required], [true, SIX]);
const fixAnswer = { stop_reason: 'end_turn', usage: { input_tokens: 1000, output_tokens: 100 }, content: [{ type: 'text', text: JSON.stringify({ title: art.draft.title, article: art.draft.body, posts: { X: 'Shorter X post. {{LINK}}' } }) }] };
const fixed = run('5-read-fix.js', { nodes: { Settings: settings, 'Fix needed?': nodeRef(needs) }, json: fixAnswer });
expect('read fix: takes the fixed X text, keeps the others as they were', [text(fixed.body, 'X'), text(fixed.body, 'LINKEDIN') === text(art.draft, 'LINKEDIN')], ['Shorter X post. {{LINK}}', true]);
expect('a failed draft is reported as failed', run('6-ready-to-submit.js', { json: { ...err } }).body.event, 'failed');

// ── Read reply ──
const replyFor = (pred) => fixture.replies.find((r) => pred(r.comment.text));
const genuine = replyFor((t) => t.includes('date format'));
const spam = replyFor((t) => t.includes('10x'));
const readReply = (r, response) => run('8-read-reply.js', { nodes: { Settings: settings, 'Build reply request': nodeRef(r.request) }, json: response ?? r.response });
const g = readReply(genuine);
expect('genuine comment: a reply and a like', [g.reply.length > 20, g.shouldLike], [true, true]);
expect('genuine reply: no long dash, no hashtag, the platform carried through', [/[—–]/.test(g.reply), /#\w/.test(g.reply), g.platform], [false, false, 'LINKEDIN']);
const sp = readReply(spam);
expect('spam: no reply, no like, a note for the author', [sp.reply, sp.shouldLike, sp.note.length > 0], ['', false, true]);
expect('a failed reply call is reported', readReply(genuine, { error: { message: 'timeout' } }).failed, true);

// ── posting jobs from the live run ──
const job = (platform, format) => {
  const j = fixture.publish.find((x) => x.platform === platform && x.job.format === format);
  return { siteUrl: 'https://example.com', me: 'urn:li:person:abc', ...j.job };
};

// LinkedIn: "little text" escaping
const RESERVED = new Set('|{}@[]()<>#\\*_~');
const firstUnescaped = (t) => {
  const s = t.replace(/\{hashtag\|\\#\|[A-Za-z0-9_]+\}/g, '');
  for (let i = 0; i < s.length; i++) {
    if (s[i] === '\\') { i++; continue; }
    if (RESERVED.has(s[i])) return s[i];
  }
  return null;
};
const liJob = job('LINKEDIN', 'ARTICLE');
const buildLi = (t, upload = { statusCode: 201 }, start = { value: { image: 'urn:li:image:1', uploadUrl: 'https://u' } }) =>
  run('14-build-post.js', { nodes: { 'LinkedIn: build image upload': nodeRef({ ...liJob, text: t }), 'LinkedIn: start image upload': nodeRef(start) }, json: upload });
const tricky = 'Data (and AI) needs owners: @team, [notes], <tags>, a_b, *stars*, ~tilde~ and a | pipe. C# too.\n\n#AIGovernance #DataQuality';
const built = buildLi(tricky);
expect('LinkedIn: every reserved character is escaped', firstUnescaped(built.postBody.commentary), null);
expect('LinkedIn: hashtags become hashtag templates', built.postBody.commentary.endsWith('{hashtag|\\#|AIGovernance} {hashtag|\\#|DataQuality}'), true);
expect('LinkedIn: the real article post passes the escaping check', firstUnescaped(buildLi(liJob.text).postBody.commentary), null);
expect('LinkedIn: an article goes out as a link card with the cover', [built.postBody.content.article.source, built.postBody.content.article.thumbnail], [liJob.articleUrl, 'urn:li:image:1']);
expect('LinkedIn: a failed cover upload stops the post', buildLi('x', { error: { message: 'boom' } }).report.event, 'publish_failed');
const readLi = (r) => run('15-read-post-result.js', { nodes: { 'LinkedIn: build post': nodeRef({ id: 'x' }) }, json: r }).report;
expect('LinkedIn: 201 + x-restli-id is reported with the post link', readLi({ statusCode: 201, headers: { 'x-restli-id': 'urn:li:share:9' } }), { event: 'published', externalId: 'urn:li:share:9', url: 'https://www.linkedin.com/feed/update/urn:li:share:9/' });

// X
const xJob = run('21-x-build.js', { nodes: { Settings: settings }, json: job('X', 'ARTICLE') });
expect('X: the image is fetched from the address n8n can reach', xJob.imageFetchUrl.startsWith('http://host.docker.internal:3000/'), true);
const xPost = (up) => run('22-x-build-post.js', { nodes: { 'X: build': nodeRef(xJob) }, json: up });
const xOk = xPost({ statusCode: 200, body: { data: { id: '123' } } });
expect('X: the post carries the uploaded media id and the filled-in link', [xOk.postBody.media.media_ids, xOk.postBody.text.includes(xJob.articleUrl)], [['123'], true]);
expect('X: no media id, no post', xPost({ statusCode: 400, body: { detail: 'bad media' } }).ready, false);
const xRead = (r) => run('23-x-read-result.js', { nodes: { 'X: build post': nodeRef({ id: 'x' }) }, json: r }).report;
expect('X: 201 is reported with the post link', xRead({ statusCode: 201, body: { data: { id: '77' } } }), { event: 'published', externalId: '77', url: 'https://x.com/i/status/77' });
expect('X: 403 (too long) is reported as failed with the reason', xRead({ statusCode: 403, body: { detail: 'Your Tweet text is too long' } }).error.includes('too long'), true);

// Facebook
const fbFor = (format, s = settings) => run('24-facebook-build.js', { nodes: { Settings: s }, json: job('FACEBOOK', format) });
const fbA = fbFor('ARTICLE');
const fbP = fbFor('POST');
expect('Facebook: an article is a link post, a plain post a photo post', [fbA.url.endsWith('/feed'), fbA.body.link, fbP.url.endsWith('/photos'), !!fbP.body.url], [true, job('FACEBOOK', 'ARTICLE').articleUrl, true, true]);
const fbRead = (b, r) => run('25-facebook-read-result.js', { nodes: { 'Facebook: build': nodeRef(b) }, json: r }).report;
expect('Facebook: photo posts are reported by their post id', fbRead(fbP, { statusCode: 200, body: { id: '9', post_id: '1_2' } }), { event: 'published', externalId: '1_2', url: 'https://www.facebook.com/1_2' });
const fbNoPage = fbFor('POST', nodeRef({ ...fixture.settings, facebookPageId: '' }));
expect('Facebook: a missing Page id says so', fbRead(fbNoPage, { error: { message: 'Invalid URL' } }).error.includes('facebookPageId'), true);

// Instagram
const igB = run('26-instagram-build.js', { nodes: { Settings: settings }, json: job('INSTAGRAM', 'POST') });
expect('Instagram: the container uses the JPEG copy of the cover', /\.jpe?g$/.test(igB.containerBody.image_url), true);
const igCheck = (r) => run('27-instagram-check.js', { nodes: { 'Instagram: build': nodeRef(igB), 'Instagram: create container': nodeRef(r) } });
expect('Instagram: a rejected image stops before publishing', igCheck({ statusCode: 400, body: { error: { message: 'only JPEG' } } }).ready, false);
const igOk = igCheck({ statusCode: 200, body: { id: 'c1' } });
expect('Instagram: a container is published by its id', [igOk.ready, igOk.publishBody.creation_id], [true, 'c1']);
const igRead = run('28-instagram-read-result.js', { nodes: { 'Instagram: check container': nodeRef(igOk), 'Instagram: publish': nodeRef({ statusCode: 200, body: { id: 'm1' } }) }, json: { statusCode: 200, body: { permalink: 'https://www.instagram.com/p/abc/' } } }).report;
expect('Instagram: reported with its permalink', igRead, { event: 'published', externalId: 'm1', url: 'https://www.instagram.com/p/abc/' });

// Threads
const thB = run('29-threads-build.js', { nodes: { Settings: settings }, json: job('THREADS', 'ARTICLE') });
expect('Threads: an image post with the link filled into the text', [thB.containerBody.media_type, thB.containerBody.text.includes(job('THREADS', 'ARTICLE').articleUrl)], ['IMAGE', true]);
const thCheck = run('30-threads-check.js', { nodes: { 'Threads: build': nodeRef(thB), 'Threads: create container': nodeRef({ statusCode: 500, error: { message: 'down' } }) } });
expect('Threads: a failed container stops before publishing', thCheck.ready, false);

// Bluesky: facets point at UTF-8 bytes
const bsB = run('32-bluesky-build.js', { nodes: { Settings: settings }, json: { ...job('BLUESKY', 'ARTICLE'), text: 'Café data 👍🏽 matters. Read https://example.com/a now #TestData #AI' } });
const bsBuild = (session, up) => run('33-bluesky-build-post.js', { nodes: { 'Bluesky: build': nodeRef(bsB), 'Bluesky: sign in': nodeRef(session) }, json: up });
const blob = { $type: 'blob', ref: { $link: 'b1' }, mimeType: 'image/jpeg', size: 1 };
const bs = bsBuild({ accessJwt: 't', did: 'did:plc:me' }, { statusCode: 200, body: { blob } });
const bytes = Buffer.from(bs.recordBody.record.text, 'utf8');
const spans = bs.recordBody.record.facets.map((f) => bytes.subarray(f.index.byteStart, f.index.byteEnd).toString('utf8'));
expect('Bluesky: hashtag and link facets point at the right bytes (after é and an emoji)', spans, ['#TestData', '#AI', 'https://example.com/a']);
expect('Bluesky: an article goes out as a link card with the cover as its image', [bs.recordBody.record.embed.$type, bs.recordBody.record.embed.external.thumb.ref.$link], ['app.bsky.embed.external', 'b1']);
expect('Bluesky: a failed sign-in is reported, not posted', bsBuild({ error: { message: '401' } }, { statusCode: 401 }).ready, false);
const bsRead = run('34-bluesky-read-result.js', { nodes: { 'Bluesky: build post': nodeRef({ id: 'x' }) }, json: { statusCode: 200, body: { uri: 'at://did:plc:me/app.bsky.feed.post/3k' } } }).report;
expect('Bluesky: reported with its bsky.app link', bsRead.url, 'https://bsky.app/profile/did:plc:me/post/3k');

// ── Collect comments ──
const collected = run('20-collect-comments.js', { nodes: { 'Who am I': nodeRef(fixture.comments.who) }, input: fixture.comments.responses });
const comments = collected[0].comments;
expect('own comments are skipped (3 of 4 per post kept)', comments.length, fixture.comments.responses.filter((r) => (r.elements || []).length).length * 3);
expect('names come from the profile projection', comments.some((c) => c.authorName === 'Rudo Moyo'), true);

// ── Split work ──
const jobs = { generate: [{ id: 'g' }], drafts: [], publish: [{ id: 'p1', platform: 'LINKEDIN' }, { id: 'p2', platform: 'BLUESKY' }, { id: 'p3', platform: 'X' }], replies: [{ id: 'r' }], likes: [], watch: [{ id: 'w', linkedinUrn: 'u' }], siteUrl: 'https://example.com' };
const split = (who) => run('0-split-work.js', { nodes: { Settings: nodeRef({ readComments: false }), 'Check in': nodeRef(jobs), ...(who ? { 'Who am I': nodeRef(who) } : {}) } }).map((x) => x.kind);
expect('posts are routed by platform', split({ sub: 'abc' }), ['generate', 'publish_linkedin', 'publish_bluesky', 'publish_x', 'reply']);
expect('LinkedIn identity failed: LinkedIn work waits; other platforms still post', split({ error: { message: '401' } }), ['generate', 'publish_bluesky', 'publish_x']);

console.log(failed ? `\n${failed} test(s) failed` : '\nAll guardrail tests passed');
process.exit(failed ? 1 : 0);
