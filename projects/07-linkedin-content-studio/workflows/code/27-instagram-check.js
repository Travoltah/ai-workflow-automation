// NODE: "Instagram: check container"  (Code node, mode: Run Once for Each Item)
// The container must exist before it can be published. If creating it failed, report that and stop.
const p = $('Instagram: build').item.json;
const r = $('Instagram: create container').item.json; // full response
const containerId = r.body?.id;
if (r.error || !(r.statusCode >= 200 && r.statusCode < 300) || !containerId) {
  const why = !p.configured ? 'instagramUserId is not set in the Settings node' : r.body?.error?.message || r.error?.message || `status ${r.statusCode}`;
  return { json: { id: p.id, ready: false, report: { event: 'publish_failed', error: `Instagram didn't accept the image or caption: ${String(why).slice(0, 300)}` } } };
}
return { json: { id: p.id, ready: true, publishUrl: `${p.base}/media_publish`, publishBody: { creation_id: String(containerId) } } };
