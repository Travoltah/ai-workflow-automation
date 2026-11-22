// NODE: "Instagram: build"  (Code node, mode: Run Once for Each Item)
// Instagram (professional accounts, "Instagram API with Instagram Login") publishes in two steps: create a media
// container from a public JPEG, then publish it. Instagram doesn't accept PNG, so the website stores a JPEG copy
// of the cover on approval. Captions can't hold links; the style check keeps them out.
const s = $('Settings').first().json;
const p = $json;
const base = `${String(s.instagramApi).replace(/\/$/, '')}/${s.graphVersion}/${s.instagramUserId}`;
return {
  json: {
    id: p.id,
    configured: !!s.instagramUserId,
    base,
    containerUrl: `${base}/media`,
    containerBody: { image_url: p.coverJpegUrl || p.coverUrl, caption: p.text },
  },
};
