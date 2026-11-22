// NODE: "Threads: build"  (Code node, mode: Run Once for Each Item)
// Threads publishes in two steps, like Instagram: create a media container (image + text), wait for Threads to
// process it (Meta suggests about 30 seconds), then publish. The text already has the article link filled in.
const s = $('Settings').first().json;
const p = $json;
const base = `${String(s.threadsApi).replace(/\/$/, '')}/v1.0/${s.threadsUserId || 'me'}`;
return {
  json: {
    id: p.id,
    base,
    containerUrl: `${base}/threads`,
    containerBody: { media_type: 'IMAGE', image_url: p.coverUrl, text: p.text },
  },
};
