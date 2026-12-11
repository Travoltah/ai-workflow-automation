// Writes the n8n credentials the workflow uses, from environment variables (.env), as JSON on stdout.
// `n8n import:credentials` encrypts them with N8N_ENCRYPTION_KEY. The ids match the workflow's credential references,
// so importing again updates the same credentials (for example after you change a key in .env).
const env = (name, fallback = '') => (process.env[name] || fallback).trim();

const credentials = [
  {
    id: 'regTrackerPg0001',
    name: 'Reg Tracker Postgres',
    type: 'postgres',
    data: {
      host: 'postgres',
      port: 5432,
      database: 'reg_tracker',
      user: env('POSTGRES_USER'),
      password: env('POSTGRES_PASSWORD'),
      ssl: 'disable',
    },
  },
  {
    id: 'regTrackerAi00001',
    name: 'Reg Tracker Anthropic',
    type: 'anthropicApi',
    // An empty key is allowed here so the install finishes; the setup console reports it as the first thing to fix.
    data: { apiKey: env('ANTHROPIC_API_KEY') },
  },
  {
    id: 'regTrackerNvidia1',
    name: 'Reg Tracker NVIDIA',
    type: 'httpHeaderAuth',
    // Used when Settings > AI provider is NVIDIA (build.nvidia.com). Empty is allowed, as for the Anthropic key.
    data: { name: 'Authorization', value: `Bearer ${env('NVIDIA_API_KEY')}` },
  },
  {
    id: 'regTrackerJira001',
    name: 'Reg Tracker Jira',
    type: 'jiraSoftwareCloudApi',
    // Placeholders work with the mock Jira. For real Jira, set JIRA_EMAIL, JIRA_API_TOKEN and JIRA_BASE_URL in .env.
    data: {
      email: env('JIRA_EMAIL', 'not-set@example.com'),
      apiToken: env('JIRA_API_TOKEN', 'not-set'),
      domain: env('JIRA_BASE_URL', 'http://mock-jira:8089'),
    },
  },
];

for (const name of ['POSTGRES_USER', 'POSTGRES_PASSWORD']) {
  if (!env(name)) {
    console.error(`[setup] ${name} is not set in .env`);
    process.exit(1);
  }
}
process.stdout.write(JSON.stringify(credentials));
