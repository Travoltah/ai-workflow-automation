-- Phase 4: governance gap assessment.
-- Assesses the organisation's own documents (policies, DPIAs, model cards) and its AI inventory against the
-- requirements that apply to each AI system in each market, and keeps a reviewed gap register.
-- Idempotent: runs on a fresh database (docker-entrypoint-initdb.d) and again on every console start, so existing installs upgrade.
\connect reg_tracker

-- ── the AI inventory: one row per AI system ─────────────────────────────────
CREATE TABLE IF NOT EXISTS reg.ai_systems (
  system_id              serial PRIMARY KEY,
  code                   text UNIQUE NOT NULL,           -- the organisation's own id, e.g. CS-CREDIT
  name                   text NOT NULL,
  purpose                text NOT NULL DEFAULT '',
  role                   text NOT NULL CHECK (role IN ('provider', 'deployer', 'both')),
  use_category           text NOT NULL DEFAULT 'other',  -- decides the EU AI Act risk tier (console/gaps.py USE_CATEGORIES)
  markets                text[] NOT NULL DEFAULT '{}',   -- where it is used or whose people it affects
  affected_people        text NOT NULL DEFAULT '',
  personal_data          boolean NOT NULL DEFAULT false,
  special_category_data  boolean NOT NULL DEFAULT false, -- health, biometric, genetic, religion, ...
  automated_decisions    boolean NOT NULL DEFAULT false, -- solely automated decisions with legal or similarly significant effects
  interacts_with_people  boolean NOT NULL DEFAULT false, -- people talk to it directly (chatbots, voice)
  generates_content      boolean NOT NULL DEFAULT false, -- produces text, images, audio or video
  human_oversight        text NOT NULL DEFAULT '',
  dpia_reference         text NOT NULL DEFAULT '',
  owner                  text NOT NULL DEFAULT '',
  status                 text NOT NULL DEFAULT 'live' CHECK (status IN ('live', 'pilot', 'planned', 'retired')),
  notes                  text NOT NULL DEFAULT '',
  is_demo                boolean NOT NULL DEFAULT false,
  updated_at             timestamptz NOT NULL DEFAULT now()
);

-- ── the organisation's documents, as extracted text ─────────────────────────
CREATE TABLE IF NOT EXISTS reg.gov_documents (
  doc_id       serial PRIMARY KEY,
  title        text NOT NULL,
  doc_type     text NOT NULL CHECK (doc_type IN ('policy', 'procedure', 'dpia', 'model_card', 'contract', 'other')),
  filename     text NOT NULL DEFAULT '',
  system_id    int REFERENCES reg.ai_systems(system_id) ON DELETE SET NULL,   -- set when it is about one system
  text         text NOT NULL,
  sha256       text NOT NULL,
  uploaded_by  text NOT NULL DEFAULT '',
  uploaded_at  timestamptz NOT NULL DEFAULT now(),
  is_demo      boolean NOT NULL DEFAULT false
);

-- ── requirement packs (console/packs/*.json), imported per region ───────────
CREATE TABLE IF NOT EXISTS reg.requirements (
  req_id           text PRIMARY KEY,
  pack             text NOT NULL,
  jurisdiction     text NOT NULL,
  framework        text NOT NULL,
  ref              text NOT NULL DEFAULT '',
  title            text NOT NULL,
  requirement      text NOT NULL,                 -- a summary in our own words, not the legal text
  evidence         text NOT NULL DEFAULT '',      -- what a document would show if it were met
  scope            text NOT NULL CHECK (scope IN ('organisation', 'system')),
  applies_if       jsonb NOT NULL DEFAULT '{}',
  effective_from   date,                          -- null: in force (date to be confirmed)
  theme            text NOT NULL,                 -- crosswalk: requirements one action can close together
  severity         text NOT NULL DEFAULT 'law' CHECK (severity IN ('law', 'best_practice')),
  parameters       jsonb NOT NULL DEFAULT '{}',   -- e.g. {"deadline_hours": 72}, compared across markets
  keywords         text[] NOT NULL DEFAULT '{}',
  source_url       text NOT NULL DEFAULT '',
  pack_status      text NOT NULL DEFAULT 'needs_review',
  imported_at      timestamptz NOT NULL DEFAULT now()
);

-- ── assessments ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS reg.assessments (
  assessment_id  serial PRIMARY KEY,
  status         text NOT NULL DEFAULT 'ready' CHECK (status IN ('ready', 'running', 'done', 'failed')),
  started_by     text NOT NULL DEFAULT '',
  created_at     timestamptz NOT NULL DEFAULT now(),
  started_at     timestamptz,
  finished_at    timestamptz,
  as_of          date NOT NULL DEFAULT current_date,   -- requirements not in force by this date are listed as upcoming
  provider       text,
  model          text,
  usage          jsonb NOT NULL DEFAULT '{}',
  error          text,
  snapshot       jsonb NOT NULL DEFAULT '{}'           -- systems, documents and packs it covered
);

-- One call to the model: a subject (the organisation or one AI system), up to 6 requirements, and the passages it may quote.
CREATE TABLE IF NOT EXISTS reg.assessment_batches (
  batch_id       serial PRIMARY KEY,
  assessment_id  int NOT NULL REFERENCES reg.assessments(assessment_id) ON DELETE CASCADE,
  system_id      int REFERENCES reg.ai_systems(system_id) ON DELETE SET NULL,
  subject        jsonb NOT NULL,           -- what the model is told about the organisation or system
  req_ids        text[] NOT NULL,
  passages       jsonb NOT NULL,           -- [{ref, doc_id, title, text}]; quotes are checked against these
  status         text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'done', 'error')),
  error          text,
  usage          jsonb
);

-- One requirement for one subject. Applicability is decided before the model is called, and kept with its reason.
CREATE TABLE IF NOT EXISTS reg.assessment_items (
  item_id         serial PRIMARY KEY,
  assessment_id   int NOT NULL REFERENCES reg.assessments(assessment_id) ON DELETE CASCADE,
  batch_id        int REFERENCES reg.assessment_batches(batch_id) ON DELETE SET NULL,
  req_id          text NOT NULL REFERENCES reg.requirements(req_id) ON DELETE CASCADE,
  system_id       int REFERENCES reg.ai_systems(system_id) ON DELETE SET NULL,
  subject_label   text NOT NULL,
  reason          text NOT NULL,           -- why it applies
  rating          text CHECK (rating IN ('met', 'partial', 'gap', 'no_evidence')),
  finding         text,
  evidence        jsonb NOT NULL DEFAULT '[]',
  suggested_fix   text,
  draft_wording   text,
  effort          text CHECK (effort IN ('small', 'medium', 'large')),
  status          text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'assessed', 'flagged', 'error')),
  verification    jsonb NOT NULL DEFAULT '{}',
  decision        text NOT NULL DEFAULT 'open' CHECK (decision IN ('open', 'accepted', 'dismissed')),
  fix_edited      text,                    -- the reviewer's version of the fix, if they changed it
  reviewer        text,
  review_note     text,
  decided_at      timestamptz,
  UNIQUE (assessment_id, req_id, system_id)
);
CREATE INDEX IF NOT EXISTS assessment_items_by_assessment ON reg.assessment_items (assessment_id);

-- ── the work for n8n: pending batches with their requirements ───────────────
CREATE OR REPLACE FUNCTION reg.assessment_work(p_assessment int) RETURNS jsonb LANGUAGE sql STABLE AS $$
  SELECT jsonb_build_object(
    'assessment_id', a.assessment_id,
    'as_of', a.as_of,
    'profile', (SELECT to_jsonb(p) FROM reg.company_profile p WHERE id = 1),
    'batches', COALESCE((
      SELECT jsonb_agg(jsonb_build_object(
               'batch_id', b.batch_id,
               'subject', b.subject,
               'passages', b.passages,
               'requirements', (SELECT jsonb_agg(jsonb_build_object(
                                  'req_id', r.req_id, 'framework', r.framework, 'ref', r.ref, 'jurisdiction', r.jurisdiction,
                                  'title', r.title, 'requirement', r.requirement, 'evidence', r.evidence) ORDER BY r.req_id)
                                FROM reg.requirements r WHERE r.req_id = ANY (b.req_ids)))
             ORDER BY b.batch_id)
      FROM reg.assessment_batches b WHERE b.assessment_id = a.assessment_id AND b.status = 'pending'), '[]'::jsonb))
  FROM reg.assessments a WHERE a.assessment_id = p_assessment;
$$;

-- Marks an assessment as running; refuses one that is not ready (so a second click does nothing).
CREATE OR REPLACE FUNCTION reg.start_assessment(p_assessment int, p_provider text, p_model text) RETURNS boolean LANGUAGE sql AS $$
  WITH u AS (
    UPDATE reg.assessments SET status = 'running', started_at = now(), provider = p_provider, model = p_model, error = NULL
    WHERE assessment_id = p_assessment AND status IN ('ready', 'failed') RETURNING 1)
  SELECT EXISTS (SELECT 1 FROM u);
$$;

-- Saves the verified results from n8n. p_results: [{batch_id, ok, error, usage, items: [{req_id, rating, finding, evidence,
-- suggested_fix, draft_wording, effort, status, verification}]}]. Requirements the model did not answer are marked 'error'.
CREATE OR REPLACE FUNCTION reg.save_assessment_results(p_assessment int, p_results jsonb) RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE
  b jsonb; i jsonb; n_saved int := 0; n_errors int := 0;
BEGIN
  FOR b IN SELECT * FROM jsonb_array_elements(COALESCE(p_results, '[]'::jsonb)) LOOP
    UPDATE reg.assessment_batches
       SET status = CASE WHEN (b->>'ok')::boolean THEN 'done' ELSE 'error' END,
           error = b->>'error', usage = b->'usage'
     WHERE batch_id = (b->>'batch_id')::int AND assessment_id = p_assessment;
    FOR i IN SELECT * FROM jsonb_array_elements(COALESCE(b->'items', '[]'::jsonb)) LOOP
      UPDATE reg.assessment_items
         SET rating = i->>'rating', finding = i->>'finding', evidence = COALESCE(i->'evidence', '[]'::jsonb),
             suggested_fix = i->>'suggested_fix', draft_wording = NULLIF(i->>'draft_wording', ''), effort = i->>'effort',
             status = i->>'status', verification = COALESCE(i->'verification', '{}'::jsonb)
       WHERE assessment_id = p_assessment AND batch_id = (b->>'batch_id')::int AND req_id = i->>'req_id';
      n_saved := n_saved + 1;
    END LOOP;
    UPDATE reg.assessment_items
       SET status = 'error', verification = jsonb_build_object('passed', false, 'removed',
             jsonb_build_array(COALESCE('AI call failed: ' || (b->>'error'), 'The model did not assess this requirement')))
     WHERE assessment_id = p_assessment AND batch_id = (b->>'batch_id')::int AND status = 'pending';
    GET DIAGNOSTICS n_errors = ROW_COUNT;
  END LOOP;
  UPDATE reg.assessments a
     SET status = 'done', finished_at = now(),
         usage = jsonb_build_object(
           'input_tokens', (SELECT COALESCE(sum((usage->>'input_tokens')::int), 0) FROM reg.assessment_batches WHERE assessment_id = a.assessment_id),
           'output_tokens', (SELECT COALESCE(sum((usage->>'output_tokens')::int), 0) FROM reg.assessment_batches WHERE assessment_id = a.assessment_id),
           'calls', (SELECT count(*) FROM reg.assessment_batches WHERE assessment_id = a.assessment_id))
   WHERE assessment_id = p_assessment;
  RETURN jsonb_build_object('saved', n_saved,
                            'errors', (SELECT count(*) FROM reg.assessment_items WHERE assessment_id = p_assessment AND status = 'error'));
END $$;

-- ── Jira tasks for accepted gaps, and updates that re-check only what changed ──
ALTER TABLE reg.assessment_items ADD COLUMN IF NOT EXISTS owner text;
ALTER TABLE reg.assessment_items ADD COLUMN IF NOT EXISTS jira_key text;
ALTER TABLE reg.assessment_items ADD COLUMN IF NOT EXISTS task_state text CHECK (task_state IN ('creating', 'created', 'failed'));
ALTER TABLE reg.assessment_items ADD COLUMN IF NOT EXISTS task_error text;
ALTER TABLE reg.assessment_items ADD COLUMN IF NOT EXISTS task_claimed_at timestamptz;
ALTER TABLE reg.assessment_items ADD COLUMN IF NOT EXISTS carried_from int;      -- copied unchanged from this assessment
ALTER TABLE reg.assessment_items ADD COLUMN IF NOT EXISTS recheck_reason text;   -- why it was assessed again
ALTER TABLE reg.assessment_items ADD COLUMN IF NOT EXISTS previous jsonb;        -- the earlier rating, decision and task
ALTER TABLE reg.assessments ADD COLUMN IF NOT EXISTS based_on int;               -- an update of this assessment
ALTER TABLE reg.assessments ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT 'full';

-- Claims the accepted gaps that have no Jira task yet (or whose task failed, or got stuck), so two calls never create the
-- same task twice. Returns nothing when Jira is switched off in Settings.
CREATE OR REPLACE FUNCTION reg.claim_gap_tasks(p_assessment int) RETURNS jsonb LANGUAGE sql AS $$
  WITH enabled AS (SELECT jira_enabled AND jira_base_url <> '' AS yes FROM reg.settings WHERE id = 1),
  claimed AS (
    UPDATE reg.assessment_items i SET task_state = 'creating', task_error = NULL, task_claimed_at = now()
     WHERE i.assessment_id = p_assessment AND i.decision = 'accepted' AND i.jira_key IS NULL
       AND (i.task_state IS NULL OR i.task_state = 'failed' OR (i.task_state = 'creating' AND i.task_claimed_at < now() - interval '10 minutes'))
       AND (SELECT yes FROM enabled)
    RETURNING i.*)
  SELECT COALESCE(jsonb_agg(jsonb_build_object(
           'item_id', c.item_id, 'assessment_id', c.assessment_id, 'req_id', c.req_id, 'subject', c.subject_label,
           'owner', c.owner, 'rating', c.rating, 'finding', c.finding, 'evidence', c.evidence,
           'fix', COALESCE(c.fix_edited, c.suggested_fix), 'draft_wording', c.draft_wording, 'effort', c.effort,
           'reviewer', c.reviewer, 'review_note', c.review_note,
           'title', r.title, 'framework', r.framework, 'ref', r.ref, 'jurisdiction', r.jurisdiction, 'theme', r.theme,
           'requirement', r.requirement, 'source_url', r.source_url) ORDER BY c.item_id), '[]'::jsonb)
  FROM claimed c JOIN reg.requirements r USING (req_id);
$$;

-- p: {keys: [{item_id, jira_key}], failures: [{item_id, error}]}
CREATE OR REPLACE FUNCTION reg.record_gap_task_keys(p jsonb) RETURNS int LANGUAGE plpgsql AS $$
DECLARE k jsonb; n int := 0;
BEGIN
  FOR k IN SELECT * FROM jsonb_array_elements(COALESCE(p->'keys', '[]'::jsonb)) LOOP
    UPDATE reg.assessment_items SET jira_key = k->>'jira_key', task_state = 'created', task_error = NULL
     WHERE item_id = (k->>'item_id')::int;
    n := n + 1;
  END LOOP;
  FOR k IN SELECT * FROM jsonb_array_elements(COALESCE(p->'failures', '[]'::jsonb)) LOOP
    UPDATE reg.assessment_items SET task_state = 'failed', task_error = left(k->>'error', 500) WHERE item_id = (k->>'item_id')::int;
  END LOOP;
  RETURN n;
END $$;
