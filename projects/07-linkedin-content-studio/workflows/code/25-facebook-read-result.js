// NODE: "Facebook: read result"  (Code node, mode: Run Once for Each Item)
// /photos answers { id, post_id }; /feed answers { id } (the post id, "pageid_postid").
const p = $('Facebook: build').item.json;
const r = $json; // full response
const id = r.body?.post_id || r.body?.id;
if (!r.error && r.statusCode >= 200 && r.statusCode < 300 && id) {
  return { json: { id: p.id, report: { event: 'published', externalId: String(id), url: `https://www.facebook.com/${id}` } } };
}
const why = !p.configured ? 'facebookPageId is not set in the Settings node' : r.body?.error?.message || r.error?.message || `status ${r.statusCode}`;
return { json: { id: p.id, report: { event: 'publish_failed', error: `Facebook didn't create the post: ${String(why).slice(0, 300)}` } } };
