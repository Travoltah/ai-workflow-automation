// NODE: "Bluesky: read result"  (Code node, mode: Run Once for Each Item)
// createRecord answers { uri: "at://did/app.bsky.feed.post/<rkey>", cid }.
const p = $('Bluesky: build post').item.json;
const r = $json; // full response
const uri = r.body?.uri || '';
const m = /^at:\/\/([^/]+)\/app\.bsky\.feed\.post\/([^/]+)$/.exec(uri);
if (!r.error && r.statusCode >= 200 && r.statusCode < 300 && m) {
  return { json: { id: p.id, report: { event: 'published', externalId: uri, url: `https://bsky.app/profile/${m[1]}/post/${m[2]}` } } };
}
const why = r.body?.message || r.body?.error || r.error?.message || `status ${r.statusCode}`;
return { json: { id: p.id, report: { event: 'publish_failed', error: `Bluesky didn't create the post: ${String(why).slice(0, 300)}` } } };
