// NODE: "Threads: check container"  (Code node, mode: Run Once for Each Item)
const p = $('Threads: build').item.json;
const r = $('Threads: create container').item.json; // full response
const containerId = r.body?.id;
if (r.error || !(r.statusCode >= 200 && r.statusCode < 300) || !containerId) {
  const why = r.body?.error?.message || r.error?.message || `status ${r.statusCode}`;
  return { json: { id: p.id, ready: false, report: { event: 'publish_failed', error: `Threads didn't accept the image or text: ${String(why).slice(0, 300)}` } } };
}
return { json: { id: p.id, ready: true, publishUrl: `${p.base}/threads_publish`, publishBody: { creation_id: String(containerId) } } };
