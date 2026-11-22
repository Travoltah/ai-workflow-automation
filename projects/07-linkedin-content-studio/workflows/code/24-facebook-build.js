// NODE: "Facebook: build"  (Code node, mode: Run Once for Each Item)
// Posts to a Facebook Page (Facebook's API can't post to personal profiles). A plain post is a photo post with the
// cover; an article is a link post, which Facebook shows as a card with the article's own image and title.
// Facebook downloads the cover itself, so coverUrl must be public (it is, once the website runs on Vercel).
const s = $('Settings').first().json;
const p = $json;
const base = `${String(s.graphApi).replace(/\/$/, '')}/${s.graphVersion}/${s.facebookPageId}`;
const article = p.format === 'ARTICLE' && p.articleUrl;
return {
  json: {
    id: p.id,
    configured: !!s.facebookPageId,
    url: article ? `${base}/feed` : `${base}/photos`,
    body: article ? { message: p.text, link: p.articleUrl } : { url: p.coverUrl, caption: p.text, published: true },
  },
};
