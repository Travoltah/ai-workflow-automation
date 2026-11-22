// NODE: "Threads: read result"  (Code node, mode: Run Once for Each Item)
const p = $('Threads: check container').item.json;
const r = $('Threads: publish').item.json; // full response
const link = $json; // "Threads: get link" (full response)
const id = r.body?.id;
if (!r.error && r.statusCode >= 200 && r.statusCode < 300 && id) {
  const url = link.body?.permalink || 'https://www.threads.net/';
  return { json: { id: p.id, report: { event: 'published', externalId: String(id), url } } };
}
const why = r.body?.error?.message || r.error?.message || `status ${r.statusCode}`;
return { json: { id: p.id, report: { event: 'publish_failed', error: `Threads didn't publish the post: ${String(why).slice(0, 300)}` } } };
