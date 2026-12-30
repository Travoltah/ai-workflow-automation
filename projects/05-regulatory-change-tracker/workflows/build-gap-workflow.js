// Builds workflows/02-gap-assessment.json from the Code node scripts in workflows/code/ (g1–g6 and 00-settings).
// Edit the scripts, then run:   node workflows/build-gap-workflow.js
// Node ids are derived from node names, so rebuilding gives the same ids and n8n updates the workflow in place.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const here = __dirname;
const code = (file) => fs.readFileSync(path.join(here, 'code', file), 'utf8').replace(/\r\n/g, '\n');
const uuid = (name) => {
  const h = crypto.createHash('md5').update(`regGapAssessment:${name}`).digest('hex');
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-5${h.slice(13, 16)}-a${h.slice(17, 20)}-${h.slice(20, 32)}`;
};
const PG = { postgres: { id: 'regTrackerPg0001', name: 'Reg Tracker Postgres' } };
const node = (name, type, typeVersion, position, parameters, extra = {}) =>
  ({ parameters, id: uuid(name), name, type, typeVersion, position, ...extra });
const codeNode = (name, file, position) =>
  node(name, 'n8n-nodes-base.code', 2, position, { mode: 'runOnceForAllItems', jsCode: code(file) });
const sql = (name, query, replacement, position) => node(name, 'n8n-nodes-base.postgres', 2.6, position,
  { operation: 'executeQuery', query, options: { queryReplacement: replacement } }, { credentials: PG });
const ifNode = (name, left, op, right, position) => node(name, 'n8n-nodes-base.if', 2.2, position, {
  conditions: {
    options: { caseSensitive: true, leftValue: '', typeValidation: 'loose', version: 2 },
    conditions: [{ id: `${uuid(name)}-c`, leftValue: left, rightValue: right, operator: op }],
    combinator: 'and',
  },
  options: {},
});
const aiOptions = { timeout: 600000, batching: { batch: { batchSize: 4, batchInterval: 1000 } } };
const retry = { onError: 'continueRegularOutput', retryOnFail: true, maxTries: 3, waitBetweenTries: 5000 };

const nodes = [
  node('Start assessment', 'n8n-nodes-base.webhook', 2.1, [0, 300],
    { httpMethod: 'POST', path: 'reg/assess', responseMode: 'responseNode', options: {} }, { webhookId: uuid('webhook reg/assess') }),
  sql('Load settings', 'SELECT reg.get_settings() AS settings, $1::jsonb AS trigger', '={{ [ JSON.stringify($json) ] }}', [200, 300]),
  codeNode('Settings', '00-settings.js', [400, 300]),
  sql('Load work', 'SELECT reg.assessment_work($1::int) AS data', "={{ [ $('Settings').first().json.body.assessment_id ] }}", [600, 300]),
  codeNode('Plan assessment', 'g1-plan-assessment.js', [800, 300]),
  ifNode('Anything to assess?', '={{ $json.hasWork }}', { type: 'boolean', operation: 'true', singleValue: true }, '', [1000, 300]),
  codeNode('One item per batch', 'g2-split-batches.js', [1200, 200]),
  ifNode('Assess on NVIDIA?', '={{ $json.provider }}', { type: 'string', operation: 'equals' }, 'nvidia', [1400, 200]),
  node('Assess (NVIDIA)', 'n8n-nodes-base.httpRequest', 4.2, [1620, 80], {
    method: 'POST', url: 'https://integrate.api.nvidia.com/v1/chat/completions',
    authentication: 'genericCredentialType', genericAuthType: 'httpHeaderAuth',
    sendBody: true, specifyBody: 'json', jsonBody: '={{ JSON.stringify($json.chatRequest) }}', options: aiOptions,
  }, { ...retry, credentials: { httpHeaderAuth: { id: 'regTrackerNvidia1', name: 'Reg Tracker NVIDIA' } } }),
  node('Assess (Anthropic)', 'n8n-nodes-base.httpRequest', 4.2, [1620, 300], {
    method: 'POST', url: 'https://api.anthropic.com/v1/messages',
    authentication: 'predefinedCredentialType', nodeCredentialType: 'anthropicApi',
    sendHeaders: true, headerParameters: { parameters: [{ name: 'anthropic-version', value: '2026-10-21' }] },
    sendBody: true, specifyBody: 'json', jsonBody: '={{ JSON.stringify($json.anthropicRequest) }}', options: aiOptions,
  }, { ...retry, credentials: { anthropicApi: { id: 'regTrackerAi00001', name: 'Reg Tracker Anthropic' } } }),
  codeNode('Verify assessment', 'g3-verify-assessment.js', [1840, 200]),
  codeNode('Nothing to assess', 'g4-nothing-to-assess.js', [1300, 440]),
  sql('Save results', 'SELECT reg.save_assessment_results($1::int, $2::jsonb) AS saved',
    '={{ [ $json.assessment_id, JSON.stringify($json.results) ] }}', [2060, 300]),
  node('Respond', 'n8n-nodes-base.respondToWebhook', 1.1, [2260, 300],
    { respondWith: 'json', responseBody: "={{ JSON.stringify({ assessment_id: $('Plan assessment').first().json.assessment_id, saved: $json.saved }) }}", options: {} }),
  // Jira tasks for accepted gaps: called by the console when a reviewer accepts a gap. Answers at once; the console reads
  // the result from the database.
  node('Create gap tasks', 'n8n-nodes-base.webhook', 2.1, [0, 700],
    { httpMethod: 'POST', path: 'reg/gap-tasks', responseMode: 'onReceived', options: {} }, { webhookId: uuid('webhook reg/gap-tasks') }),
  sql('Claim accepted gaps', 'SELECT reg.get_settings() AS settings, reg.claim_gap_tasks($1::int) AS items',
    '={{ [ $json.body.assessment_id ] }}', [200, 700]),
  codeNode('Plan gap tasks', 'g5-plan-gap-tasks.js', [400, 700]),
  node('Create gap Jira task', 'n8n-nodes-base.httpRequest', 4.2, [600, 700], {
    method: 'POST', url: '={{ $json.url }}', authentication: 'predefinedCredentialType', nodeCredentialType: 'jiraSoftwareCloudApi',
    sendBody: true, specifyBody: 'json', jsonBody: '={{ JSON.stringify($json.body) }}', options: {},
  }, { onError: 'continueRegularOutput', credentials: { jiraSoftwareCloudApi: { id: 'regTrackerJira001', name: 'Reg Tracker Jira' } } }),
  codeNode('Collect gap task keys', 'g6-collect-gap-task-keys.js', [800, 700]),
  sql('Record gap task keys', 'SELECT reg.record_gap_task_keys($1::jsonb) AS saved', '={{ [ JSON.stringify($json) ] }}', [1000, 700]),
  node('Note: overview', 'n8n-nodes-base.stickyNote', 1, [-40, -120], {
    width: 760, height: 380, color: 4,
    content: [
      '## Governance gap assessment (phase 4)',
      'Started from the setup console (**Gap assessment** page), never on a schedule.',
      '',
      '**Code decides, before this workflow runs:** which requirements apply to the organisation and to each AI system in each market (console/gaps.py), and which document passages each call may quote.',
      '',
      '**The model** rates each requirement: met, partly met, gap or no evidence, with quotes, a suggested fix and draft policy wording.',
      '',
      '**Code checks** every quote word for word against the passages sent. Nothing is rated met without a verified quote.',
      '',
      '**A person** accepts or dismisses each gap in the console. An accepted gap becomes a Jira task for its owner (lower branch).',
    ].join('\n'),
  }),
];

const link = (...targets) => ({ main: targets.map((t) => (Array.isArray(t) ? t : [t]).map((n) => ({ node: n, type: 'main', index: 0 }))) });
const connections = {
  'Start assessment': link('Load settings'),
  'Load settings': link('Settings'),
  Settings: link('Load work'),
  'Load work': link('Plan assessment'),
  'Plan assessment': link('Anything to assess?'),
  'Anything to assess?': link('One item per batch', 'Nothing to assess'),
  'One item per batch': link('Assess on NVIDIA?'),
  'Assess on NVIDIA?': link('Assess (NVIDIA)', 'Assess (Anthropic)'),
  'Assess (NVIDIA)': link('Verify assessment'),
  'Assess (Anthropic)': link('Verify assessment'),
  'Verify assessment': link('Save results'),
  'Nothing to assess': link('Save results'),
  'Save results': link('Respond'),
  'Create gap tasks': link('Claim accepted gaps'),
  'Claim accepted gaps': link('Plan gap tasks'),
  'Plan gap tasks': link('Create gap Jira task'),
  'Create gap Jira task': link('Collect gap task keys'),
  'Collect gap task keys': link('Record gap task keys'),
};

const workflow = {
  name: 'Reg Tracker · Governance gap assessment',
  nodes, connections,
  settings: { executionOrder: 'v1' },
  pinData: {}, active: false, meta: { templateCredsSetupCompleted: true },
  id: 'regGapAssessment',
};
const out = path.join(here, '02-gap-assessment.json');
fs.writeFileSync(out, `${JSON.stringify(workflow, null, 2)}\n`);
console.log(`wrote ${path.relative(process.cwd(), out)}: ${nodes.length} nodes`);
