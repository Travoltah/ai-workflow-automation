// NODE: "Build fix request"  (Code node, mode: Run Once for Each Item)
// Sends the exact problems the style check found, and asks for the smallest rewrite that fixes them.
const s = $('Settings').first().json;
const ctx = $('Check in').first().json.context || {};
const d = $json;
const article = d.format === 'ARTICLE';
const P = ctx.platforms || {};
const label = (p) => (P[p] && P[p].label) || p;
const where = (part) => (part === 'article' ? 'article' : part === 'title' ? 'title' : part === 'images' ? 'images' : `${label(part)} post`);
const problems = d.lint.errors.map((e) => `- [${where(e.part || 'text')}] ${e.message}${e.excerpt ? ` Here: "${e.excerpt}"` : ''}`).join('\n');
const platforms = d.draft.posts.map((p) => p.platform);
const SCHEMA = {
  type: 'object', additionalProperties: false, required: ['title', 'article', 'posts'],
  properties: {
    title: { type: 'string' },
    article: { type: 'string' },
    posts: { type: 'object', additionalProperties: false, required: platforms, properties: Object.fromEntries(platforms.map((p) => [p, { type: 'string' }])) },
  },
};
const posts = d.draft.posts
  .map((p) => `<post platform="${p.platform}" name="${label(p.platform)}" max_characters="${(P[p.platform] && P[p.platform].max) || ''}">\n${p.text}\n</post>`)
  .join('\n\n');
return {
  json: {
    id: d.id,
    anthropicRequest: {
      model: s.model,
      max_tokens: (article ? 12000 : 4000) + 800 * platforms.length,
      system: 'You edit drafts so they pass a house style check. Fix only what is listed and keep everything else word for word. Never use a long dash (— or –). Keep the {{LINK}} and {{INFOGRAPHIC}} markers where they are unless a problem is about them. A post that is too long must be shortened to fit its platform.',
      output_config: { effort: 'low', format: { type: 'json_schema', schema: SCHEMA } },
      messages: [{
        role: 'user',
        content: `Problems to fix:\n${problems}\n\n<title>${d.draft.title || ''}</title>\n\n<article>\n${d.draft.body || ''}\n</article>\n\n${posts}\n\nReturn the title, the article and every post, keyed by its platform id.${article ? '' : ' There is no article: return "" for it.'}`,
      }],
    },
  },
};
