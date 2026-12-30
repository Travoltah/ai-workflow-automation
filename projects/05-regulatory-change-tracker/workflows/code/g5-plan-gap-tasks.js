// NODE: "Plan gap tasks"  (Code node, mode: Run Once for All Items)   · workflow 02, governance gap assessment
// One Jira task per gap a reviewer accepted, for the owner they named. "Claim accepted gaps" has already marked them
// as being created, so a second call cannot create the same task twice; it returns nothing when Jira is off.
const row = $input.first().json;
const settings = row.settings;
const gaps = row.items || [];
if (!gaps.length) return [];
const base = settings.jiraBaseUrl.replace(/\/$/, '');
const cell = (v) => String(v ?? '').replace(/[{}|]/g, '').replace(/\r?\n/g, ' ');
const RATING = { gap: 'Gap', no_evidence: 'No evidence', partial: 'Partly met' };
const slug = (s) => String(s).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');

return gaps.map((g) => ({ json: {
  item_id: g.item_id,
  url: `${base}/rest/api/2/issue`,
  body: { fields: {
    project: { key: settings.jiraProjectKey },
    issuetype: { name: settings.jiraIssueType },
    summary: `[Gap][${g.jurisdiction}] ${g.title}: ${g.subject}`.slice(0, 250),
    labels: ['governance-gap', `jurisdiction-${g.jurisdiction.toLowerCase()}`, `theme-${slug(g.theme)}`],
    description: [
      `h3. ${cell(g.title)}`,
      `${cell(g.framework)}, ${cell(g.ref)} (${g.jurisdiction})${g.source_url ? ` · [source|${g.source_url}]` : ''} · *${RATING[g.rating] || g.rating}* · ${cell(g.subject)}`,
      '', `*Owner:* ${cell(g.owner) || 'not set'}${g.effort ? ` · *Effort:* ${g.effort}` : ''}`,
      '', 'h4. What is needed', cell(g.fix),
      '', 'h4. What the assessment found', cell(g.finding),
      ...(g.evidence?.length ? ['', 'h4. From your documents (quoted)', ...g.evidence.map((e) => `* _"${cell(e.quote)}"_ (${cell(e.title)})`)] : []),
      ...(g.draft_wording ? ['', 'h4. Draft policy wording', `{quote}${cell(g.draft_wording)}{quote}`] : []),
      '', 'h4. The requirement (summary, not the legal text)', cell(g.requirement),
      '', `_Gap assessment #${g.assessment_id}. Accepted by ${cell(g.reviewer)}${g.review_note ? `: ${cell(g.review_note)}` : ''}. Rated by AI, quotes checked by code, reviewed by a person. Not legal advice._`,
    ].join('\n'),
  } },
} }));
