// NODE: "Instagram: read result"  (Code node, mode: Run Once for Each Item)
// media_publish answers { id }; the permalink comes from a second (read-only) call.
const p = $('Instagram: check container').item.json;
const r = $('Instagram: publish').item.json; // full response
const link = $json; // "Instagram: get link" (full response)
const id = r.body?.id;
if (!r.error && r.statusCode >= 200 && r.statusCode < 300 && id) {
  const url = link.body?.permalink || 'https://www.instagram.com/';
  return { json: { id: p.id, report: { event: 'published', externalId: String(id), url } } };
}
const why = r.body?.error?.message || r.error?.message || `status ${r.statusCode}`;
return { json: { id: p.id, report: { event: 'publish_failed', error: `Instagram didn't publish the post: ${String(why).slice(0, 300)}` } } };
