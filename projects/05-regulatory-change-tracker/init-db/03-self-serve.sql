-- Self-serve setup: settings in the database (edited in the setup console, read by the workflow),
-- a log of every configuration change, control library metadata and the source catalogue.
-- Idempotent. Postgres runs it on first start; the console also applies it on every start, so existing installs upgrade.

\connect reg_tracker

-- ───────────────────────────── settings ─────────────────────────────
-- One row. The workflow's first step reads reg.get_settings(), so a change here applies on the next run.
CREATE TABLE IF NOT EXISTS reg.settings (
  id                int PRIMARY KEY DEFAULT 1 CHECK (id = 1),
  mode              text NOT NULL DEFAULT 'demo' CHECK (mode IN ('demo', 'own')),   -- demo: fictional regulators and mock Jira
  triage_model      text NOT NULL DEFAULT 'claude-haiku-5-5',
  analysis_model    text NOT NULL DEFAULT 'claude-opus-5-5',
  max_briefs        int  NOT NULL DEFAULT 8 CHECK (max_briefs BETWEEN 0 AND 50),
  jira_enabled      boolean NOT NULL DEFAULT true,
  jira_base_url     text NOT NULL DEFAULT 'http://mock-jira:8089',
  jira_project_key  text NOT NULL DEFAULT 'REG',
  jira_issue_type   text NOT NULL DEFAULT 'Task',
  slack_webhook_url text NOT NULL DEFAULT '',
  public_url        text NOT NULL DEFAULT 'http://localhost:5678',              -- where people open the review and report pages
  updated_at        timestamptz NOT NULL DEFAULT now(),
  updated_by        text                                                       -- NULL until someone saves the settings
);
INSERT INTO reg.settings (id) VALUES (1) ON CONFLICT (id) DO NOTHING;
-- Which API runs the two AI steps: Anthropic (Claude) or NVIDIA (build.nvidia.com, OpenAI-compatible, e.g. nvidia/nemotron-3-ultra-550b-a55b).
ALTER TABLE reg.settings ADD COLUMN IF NOT EXISTS llm_provider text NOT NULL DEFAULT 'anthropic' CHECK (llm_provider IN ('anthropic', 'nvidia'));

-- The workflow's Settings step. Keys match the names the workflow's Code nodes already use.
CREATE OR REPLACE FUNCTION reg.get_settings() RETURNS jsonb LANGUAGE sql STABLE AS $$
  SELECT jsonb_build_object(
    'mode',            s.mode,
    'llmProvider',     s.llm_provider,
    'triageModel',     s.triage_model,
    'analysisModel',   s.analysis_model,
    'maxBriefs',       s.max_briefs,
    'collectorUrl',    'http://collector:8000',
    'jiraEnabled',     s.jira_enabled AND s.jira_base_url <> '',
    'jiraBaseUrl',     rtrim(s.jira_base_url, '/'),
    'jiraProjectKey',  s.jira_project_key,
    'jiraIssueType',   s.jira_issue_type,
    'slackWebhookUrl', s.slack_webhook_url,
    'reportUrl',       rtrim(s.public_url, '/') || '/webhook/reg/report',
    'reviewUrl',       rtrim(s.public_url, '/') || '/webhook/reg/review',
    'decideUrl',       rtrim(s.public_url, '/') || '/webhook/reg/decide')
  FROM reg.settings s WHERE s.id = 1
$$;

-- ───────────────────────────── configuration audit log ─────────────────────────────
-- Who changed the profile, markets, controls, sources or settings, when, and what.
CREATE TABLE IF NOT EXISTS reg.config_changes (
  change_id  serial PRIMARY KEY,
  at         timestamptz NOT NULL DEFAULT now(),
  who        text NOT NULL,
  area       text NOT NULL,          -- profile | markets | controls | sources | settings | mode
  action     text NOT NULL,
  detail     jsonb NOT NULL DEFAULT '{}'
);

-- ───────────────────────────── controls: where each one came from ─────────────────────────────
ALTER TABLE reg.controls ADD COLUMN IF NOT EXISTS framework     text;   -- e.g. 'NIST AI RMF 1.0'; NULL for your own controls
ALTER TABLE reg.controls ADD COLUMN IF NOT EXISTS framework_ref text;   -- e.g. 'GOVERN 1.6'

-- ───────────────────────────── sources added in the console ─────────────────────────────
-- Only these can be deleted there; the built-in catalogue below is reloaded on every start, so its entries are switched off instead.
ALTER TABLE reg.sources ADD COLUMN IF NOT EXISTS added_in_console boolean NOT NULL DEFAULT false;

-- ───────────────────────────── source catalogue ─────────────────────────────
-- Real sources, checked reachable and returning items on 2026-12-10. All OFF by default: switch them on in the
-- setup console (Sources). The first check of a source only records a baseline, at no AI cost.
-- Not included because they failed that check: FTC press releases (404), ICO news (404), OAIC (blocks automated requests).
INSERT INTO reg.sources (code, jurisdiction, regulator, name, method, url, config, topics, is_mock, active, check_every_hours) VALUES
('uk-legislation-new', 'UK', 'legislation.gov.uk (The National Archives)', 'New legislation', 'rss',
 'https://www.legislation.gov.uk/new/data.feed', '{"fetch_pages": false, "max_items": 20}', ARRAY['legislation'], false, false, 24),
('uk-dsit-news', 'UK', 'Department for Science, Innovation and Technology', 'News and communications', 'rss',
 'https://www.gov.uk/search/news-and-communications.atom?organisations%5B%5D=department-for-science-innovation-and-technology',
 '{"fetch_pages": false, "max_items": 20}', ARRAY['AI', 'data', 'digital'], false, false, 24),
('uk-aisi-news', 'UK', 'AI Security Institute', 'News and communications', 'rss',
 'https://www.gov.uk/search/news-and-communications.atom?organisations%5B%5D=ai-security-institute',
 '{"fetch_pages": false, "max_items": 20}', ARRAY['AI'], false, false, 24),
('uk-fca-news', 'UK', 'Financial Conduct Authority (FCA)', 'News', 'rss',
 'https://www.fca.org.uk/news/rss.xml', '{"fetch_pages": false, "max_items": 20}', ARRAY['financial services', 'consumer protection'], false, false, 24),
('eu-edpb-news', 'EU', 'European Data Protection Board (EDPB)', 'News', 'rss',
 'https://www.edpb.europa.eu/feed/news_en', '{"fetch_pages": false, "max_items": 20}', ARRAY['data protection'], false, false, 24),
('eu-edps-news', 'EU', 'European Data Protection Supervisor (EDPS)', 'News', 'rss',
 'https://www.edps.europa.eu/feed/news_en', '{"fetch_pages": false, "max_items": 20}', ARRAY['data protection', 'AI'], false, false, 24),
('us-cfpb-newsroom', 'US', 'Consumer Financial Protection Bureau (CFPB)', 'Newsroom', 'rss',
 'https://www.consumerfinance.gov/about-us/newsroom/feed/', '{"fetch_pages": false, "max_items": 20}', ARRAY['consumer finance'], false, false, 24),
('za-inforegulator-news', 'ZA', 'Information Regulator (South Africa)', 'News (updated a few times a year)', 'rss',
 'https://www.inforegulator.org.za/feed/', '{"fetch_pages": false, "max_items": 20}', ARRAY['data protection'], false, false, 24)
ON CONFLICT (code) DO UPDATE SET jurisdiction = EXCLUDED.jurisdiction, regulator = EXCLUDED.regulator, name = EXCLUDED.name, method = EXCLUDED.method,
  url = EXCLUDED.url, config = EXCLUDED.config, topics = EXCLUDED.topics, is_mock = EXCLUDED.is_mock;

-- ───────────────────────────── feedback on briefs ─────────────────────────────
-- "Was this brief useful?" on the review form, saved with the decision. Stays in this database.
ALTER TABLE reg.changes ADD COLUMN IF NOT EXISTS brief_useful text CHECK (brief_useful IN ('yes', 'partly', 'no'));

-- The decision plus the optional rating; the 4-argument reg.decide does the work.
CREATE OR REPLACE FUNCTION reg.decide(p_change int, p_decision text, p_reviewer text, p_note text, p_useful text)
RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE r jsonb;
BEGIN
  r := reg.decide(p_change, p_decision, p_reviewer, p_note);
  IF (r->>'ok')::boolean AND p_useful IN ('yes', 'partly', 'no') THEN
    UPDATE reg.changes SET brief_useful = p_useful WHERE change_id = p_change;
  END IF;
  RETURN r;
END $$;
