// NODE: "X: read result"  (Code node, mode: Run Once for Each Item)
// X answers 201 with { data: { id, text } }.
const p = $('X: build post').item.json;
const r = $json; // full response
const id = r.body?.data?.id;
if (!r.error && r.statusCode >= 200 && r.statusCode < 300 && id) {
  return { json: { id: p.id, report: { event: 'published', externalId: String(id), url: `https://x.com/i/status/${id}` } } };
}
const why = r.error?.message || r.body?.detail || r.body?.title || r.body?.errors?.[0]?.message || `status ${r.statusCode}`;
return { json: { id: p.id, report: { event: 'publish_failed', error: `X didn't create the post: ${String(why).slice(0, 300)}` } } };
