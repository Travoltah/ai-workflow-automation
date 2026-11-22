// NODE: "Bluesky: build"  (Code node, mode: Run Once for Each Item)
// Bluesky (AT Protocol): sign in with an app password, upload the cover as a blob (max 1 MB: the JPEG copy is
// well under), then create the post record. An article goes out as a link card; a plain post with the image.
const s = $('Settings').first().json;
const p = $json;
const publicBase = String(p.siteUrl || '').replace(/\/$/, '');
const local = (u) => (publicBase && String(u).startsWith(publicBase) ? s.siteUrl.replace(/\/$/, '') + String(u).slice(publicBase.length) : u);
return { json: { ...p, imageFetchUrl: local(p.coverJpegUrl || p.coverUrl) } };
