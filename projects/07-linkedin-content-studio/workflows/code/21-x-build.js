// NODE: "X: build"  (Code node, mode: Run Once for Each Item)
// X (Twitter) posts in two steps: upload the cover (media upload), then create the post with its media id.
// The text already has the article link filled in; X shortens every link to 23 characters.
const s = $('Settings').first().json;
const p = $json;
const publicBase = String(p.siteUrl || '').replace(/\/$/, '');
const local = (u) => (publicBase && String(u).startsWith(publicBase) ? s.siteUrl.replace(/\/$/, '') + String(u).slice(publicBase.length) : u);
return { json: { ...p, imageFetchUrl: local(p.coverJpegUrl || p.coverUrl) } };
