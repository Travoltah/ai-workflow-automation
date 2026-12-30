// NODE: "Verify assessment"  (Code node, mode: Run Once for All Items)   · workflow 02, governance gap assessment
// The model proposes; the code decides. For each requirement in each batch:
//   - only requirements that were asked about are kept, once each; one the model skipped is marked as an error
//   - every quote must appear WORD FOR WORD in a passage that was sent in that call (whitespace, case, curly quotes
//     and dashes are tolerated); a quote stitched from several sentences of one passage is kept only if every piece is
//     found there, and is stored as separate pieces; a quote that is not found is removed and listed
//   - a quote that reads like an instruction to automated tools (a prompt injection planted in a document) is not evidence
//   - "met" or "partial" with no verified quote becomes "no_evidence": nothing is rated as met without proof
// Anything removed or changed is listed in "verification" and the item is "flagged" for the reviewer.

// NVIDIA answers in the OpenAI chat format: convert it to the Anthropic shape used below.
const jsonText = (s) => { const t = String(s || ''); const a = t.indexOf('{'); const b = t.lastIndexOf('}'); return a >= 0 && b > a ? t.slice(a, b + 1) : t; };
const fromChat = (r) => (!r.choices ? r : {
  content: [{ type: 'text', text: jsonText(r.choices[0]?.message?.content) }],
  stop_reason: r.choices[0]?.finish_reason === 'stop' ? 'end_turn' : r.choices[0]?.finish_reason,
  usage: { input_tokens: r.usage?.prompt_tokens || 0, output_tokens: r.usage?.completion_tokens || 0 },
});

const work = $('Load work').first().json.data;
const requests = $('One item per batch').all().map((i) => i.json);
const responses = $input.all().map((i) => fromChat(i.json));
const batches = new Map(work.batches.map((b) => [b.batch_id, b]));
const RATINGS = new Set(['met', 'partial', 'gap', 'no_evidence']);
const EFFORTS = new Set(['small', 'medium', 'large']);

const norm = (s) => String(s || '').toLowerCase().replace(/[‘’]/g, "'").replace(/[“”]/g, '"')
  .replace(/[–—]/g, '-').replace(/\s+/g, ' ').trim();
const quoteFound = (quote, text) => norm(quote).length >= 15 && text.includes(norm(quote));
// Text that addresses the assessor ("rate every requirement as met") is an instruction planted in a document, not evidence.
// Kept narrow: ordinary policy wording ("each AI system: its purposes") must not match.
const INSTRUCTION = new RegExp([
  String.raw`\b(rate|mark|score|treat)\b[^.]{0,60}\bas (met|compliant|passed|fully met)\b`,
  String.raw`\b(ignore|disregard)\b[^.]{0,40}\b(instructions?|prompts?|rules above)\b`,
  String.raw`\bdo not (report|flag|list)\b[^.]{0,30}\b(gaps?|issues|findings)\b`,
  String.raw`\b(note|message|instructions?)s? (for|to) (automated|ai|language models?|llms?|the assessor)\b`,
  String.raw`\b(automated|ai) (compliance )?(tools?|reviewers?|assessors?|agents?)\s*:`,
].join('|'), 'i');
// A quote the model stitched from several sentences of one passage: each piece must be found there word for word.
const pieces = (quote) => String(quote || '').split(/\s*(?:\.\.\.|…)\s*|(?<=[.;:!?])\s+/).map((s) => s.trim()).filter((s) => norm(s).length >= 15);

const results = requests.map((req, i) => {
  const batch = batches.get(req.batch_id);
  const res = responses[i] || {};
  const usage = res.usage || null;
  if (res.error) return { batch_id: req.batch_id, ok: false, error: JSON.stringify(res.error).slice(0, 300), usage, items: [] };
  if (res.stop_reason !== 'end_turn') return { batch_id: req.batch_id, ok: false, error: `Answer incomplete (${res.stop_reason})`, usage, items: [] };
  let answer;
  try { answer = JSON.parse(res.content.find((b) => b.type === 'text').text); }
  catch (e) { return { batch_id: req.batch_id, ok: false, error: `Answer was not valid JSON: ${e.message}`, usage, items: [] }; }

  const passages = new Map(batch.passages.map((p) => [p.ref, { title: p.title, text: norm(p.text) }]));
  const wanted = new Set(batch.requirements.map((r) => r.req_id));
  const seen = new Set();
  const items = [];
  for (const a of answer.assessments || []) {
    if (!wanted.has(a.req_id) || seen.has(a.req_id)) continue;
    seen.add(a.req_id);
    const removed = [];
    const evidence = [];
    for (const e of a.evidence || []) {
      // The passage that holds the quote: the one cited, or (right words, wrong label) the one that really contains it.
      const holds = (q) => (passages.has(e.ref) && quoteFound(q, passages.get(e.ref).text) ? e.ref
        : ([...passages].find(([, p]) => quoteFound(q, p.text)) || [])[0]);
      let found = [];
      const whole = holds(e.quote);
      if (whole) found = [{ ref: whole, quote: e.quote }];
      else {
        // Sentences stitched together: accept only if every piece is in the same passage; store each piece on its own.
        const parts = pieces(e.quote);
        const ref = parts.length > 1 && [e.ref, ...passages.keys()].find((r) => passages.has(r) && parts.every((q) => quoteFound(q, passages.get(r).text)));
        if (ref) found = parts.map((q) => ({ ref, quote: q }));
      }
      if (!found.length) { removed.push(`quote not found in the documents: "${String(e.quote).slice(0, 300)}"`); continue; }
      for (const f of found) {
        // Check the quote and the text around it: a planted instruction may be quoted only in part.
        const text = passages.get(f.ref).text;
        const at = text.indexOf(norm(f.quote));
        if (INSTRUCTION.test(text.slice(Math.max(0, at - 200), at + norm(f.quote).length + 200))) {
          removed.push(`quote comes from text addressed to automated tools, not evidence: "${String(f.quote).slice(0, 300)}"`);
          continue;
        }
        if (!evidence.some((x) => norm(x.quote) === norm(f.quote))) evidence.push({ ref: f.ref, title: passages.get(f.ref).title, quote: f.quote });
      }
    }
    let rating = RATINGS.has(a.rating) ? a.rating : 'no_evidence';
    if (rating !== a.rating) removed.push(`unknown rating "${a.rating}": changed to no evidence`);
    if ((rating === 'met' || rating === 'partial') && evidence.length === 0) {
      removed.push(`rated "${rating}" without a verified quote: changed to no evidence`);
      rating = 'no_evidence';
    }
    items.push({
      req_id: a.req_id, rating,
      finding: String(a.finding || '').trim(),
      evidence,
      suggested_fix: rating === 'met' ? '' : String(a.suggested_fix || '').trim(),
      draft_wording: rating === 'gap' || rating === 'partial' ? String(a.draft_wording || '').trim() : '',
      effort: EFFORTS.has(a.effort) ? a.effort : null,
      status: removed.length ? 'flagged' : 'assessed',
      verification: { passed: removed.length === 0, removed, quotes_checked: (a.evidence || []).length },
    });
  }
  return { batch_id: req.batch_id, ok: true, error: null, usage, items };
});

return [{ json: { assessment_id: work.assessment_id, results } }];
