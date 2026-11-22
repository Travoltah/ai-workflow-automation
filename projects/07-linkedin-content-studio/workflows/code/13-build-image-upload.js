// NODE: "LinkedIn: build image upload"  (Code node, mode: Run Once for Each Item)
// LinkedIn images are uploaded in two steps: ask for an upload URL, then PUT the bytes there.
// The cover was rendered and stored by the website when the post was approved.
const s = $('Settings').first().json;
const p = $json;
// The website reports its public address; n8n may reach it at another (e.g. host.docker.internal locally).
const publicBase = String(p.siteUrl || '').replace(/\/$/, '');
const local = (u) => (publicBase && String(u).startsWith(publicBase) ? s.siteUrl.replace(/\/$/, '') + String(u).slice(publicBase.length) : u);
return { json: { ...p, coverFetchUrl: local(p.coverUrl), uploadBody: { initializeUploadRequest: { owner: p.me } } } };
