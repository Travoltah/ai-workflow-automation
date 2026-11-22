// NODE: "Bluesky: build post"  (Code node, mode: Run Once for Each Item)
// Builds the app.bsky.feed.post record. Hashtags and links only become clickable through "facets", which point at
// UTF-8 byte offsets in the text (not character offsets), so they are counted here byte by byte.
const p = $('Bluesky: build').item.json;
const session = $('Bluesky: sign in').item.json;
const up = $json; // "Bluesky: upload image" (full response)

const fail = (why) => ({ json: { id: p.id, ready: false, report: { event: 'publish_failed', error: `Bluesky: ${String(why).slice(0, 300)}` } } });
if (!session || session.error || !session.accessJwt || !session.did) return fail(`signing in failed (${session?.error?.message || session?.message || 'no session'}). Check the handle and app password.`);
const blob = up.body?.blob;
if (up.error || !(up.statusCode >= 200 && up.statusCode < 300) || !blob) return fail(`uploading the image failed (${up.body?.message || up.error?.message || `status ${up.statusCode}`})`);

function utf8Length(str) {
  let n = 0;
  for (const ch of str) {
    const c = ch.codePointAt(0);
    n += c < 0x80 ? 1 : c < 0x800 ? 2 : c < 0x10000 ? 3 : 4;
  }
  return n;
}
const text = String(p.text || '');
const facets = [];
const find = (re, feature) => {
  for (const m of text.matchAll(re)) {
    const lead = m[1] || '';
    const start = utf8Length(text.slice(0, m.index + lead.length));
    const token = m[0].slice(lead.length);
    facets.push({ index: { byteStart: start, byteEnd: start + utf8Length(token) }, features: [feature(token)] });
  }
};
find(/(^|\s)(#[A-Za-z][A-Za-z0-9_]*)/g, (t) => ({ $type: 'app.bsky.richtext.facet#tag', tag: t.slice(1) }));
find(/(^|\s)(https?:\/\/[^\s]+[^\s.,!?;:)])/g, (t) => ({ $type: 'app.bsky.richtext.facet#link', uri: t }));

const embed = p.format === 'ARTICLE' && p.articleUrl
  ? { $type: 'app.bsky.embed.external', external: { uri: p.articleUrl, title: String(p.title || '').slice(0, 300), description: String(p.excerpt || '').slice(0, 1000), thumb: blob } }
  : { $type: 'app.bsky.embed.images', images: [{ alt: String(p.title || 'Cover image').slice(0, 1000), image: blob, aspectRatio: { width: 1920, height: 1080 } }] };

return {
  json: {
    id: p.id,
    ready: true,
    did: session.did,
    auth: `Bearer ${session.accessJwt}`,
    recordBody: {
      repo: session.did,
      collection: 'app.bsky.feed.post',
      record: { $type: 'app.bsky.feed.post', text, facets, embed, langs: ['en'], createdAt: new Date().toISOString() },
    },
  },
};
