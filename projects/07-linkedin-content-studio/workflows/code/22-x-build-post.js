// NODE: "X: build post"  (Code node, mode: Run Once for Each Item)
// After the media upload: the post request, or a failure report if the image didn't upload (no post without it).
const p = $('X: build').item.json;
const up = $json; // "X: upload image" (full response)
const body = up.body || {};
const mediaId = body.data?.id || body.media_id_string || (body.media_id ? String(body.media_id) : '');
if (up.error || !(up.statusCode >= 200 && up.statusCode < 300) || !mediaId) {
  const why = up.error?.message || body.detail || body.title || body.errors?.[0]?.message || `status ${up.statusCode}`;
  return { json: { id: p.id, ready: false, report: { event: 'publish_failed', error: `X: uploading the image failed (${String(why).slice(0, 200)})` } } };
}
return { json: { id: p.id, ready: true, postBody: { text: p.text, media: { media_ids: [String(mediaId)] } } } };
