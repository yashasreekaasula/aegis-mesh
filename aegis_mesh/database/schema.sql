CREATE TABLE IF NOT EXISTS executions(
    execution_id uuid PRIMARY KEY,
    started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    finished_at timestamptz,
    status text NOT NULL CHECK (status IN ('running','completed','failed')),
    error_type text,
    version text NOT NULL
);
CREATE INDEX IF NOT EXISTS executions_time ON executions(started_at DESC);
CREATE TABLE IF NOT EXISTS agent_traces(
    execution_id uuid NOT NULL REFERENCES executions,
    step integer NOT NULL CHECK(step > 0),
    agent text NOT NULL,
    status text NOT NULL,
    duration_ms double precision NOT NULL CHECK(duration_ms >= 0),
    detail jsonb NOT NULL,
    PRIMARY KEY(execution_id,step)
);
CREATE OR REPLACE VIEW tool_calls AS SELECT * FROM agent_traces WHERE agent='invoke_tool';
CREATE OR REPLACE VIEW verification_results AS SELECT * FROM agent_traces WHERE agent='verify';
CREATE OR REPLACE VIEW policy_denials AS SELECT * FROM agent_traces WHERE status='permission_denied';
CREATE OR REPLACE VIEW model_usage AS SELECT execution_id,step,detail->>'model' AS model,
    (detail->>'prompt_tokens')::int AS input_tokens, (detail->>'completion_tokens')::int AS output_tokens
    FROM agent_traces WHERE detail ? 'model';

CREATE TABLE IF NOT EXISTS checkpoints(
    id uuid PRIMARY KEY,
    execution_id uuid NOT NULL,
    origin text NOT NULL CHECK(origin IN ('external','internal')),
    agent text NOT NULL,
    operation text NOT NULL,
    binding text NOT NULL,
    reason text NOT NULL,
    state text NOT NULL CHECK(state IN ('pending','approved','denied','expired','claimed','succeeded','failed')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL DEFAULT clock_timestamp()+interval '3 minutes',
    decided_at timestamptz,
    claimed_at timestamptz,
    finished_at timestamptz,
    risk double precision,
    input_chars integer,
    method text
);
CREATE INDEX IF NOT EXISTS checkpoints_queue ON checkpoints(state,created_at DESC);
CREATE INDEX IF NOT EXISTS checkpoints_runs ON checkpoints(execution_id);

-- Connected runtimes have distinct identities. Existing v1 history stays local.
CREATE TABLE IF NOT EXISTS organizations (
    org uuid PRIMARY KEY, name text NOT NULL, created_at timestamptz DEFAULT now()
);
INSERT INTO organizations(org,name) VALUES ('00000000-0000-0000-0000-000000000001','Local workspace')
ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS connected_agents (
    org uuid REFERENCES organizations, id uuid, name text NOT NULL,
    framework text NOT NULL, version text, last_seen timestamptz,
    suspended boolean NOT NULL DEFAULT false, revision integer NOT NULL DEFAULT 1,
    PRIMARY KEY(org,id), UNIQUE(org,name)
);
CREATE TABLE IF NOT EXISTS principals (
    org uuid REFERENCES organizations, id uuid, label text NOT NULL,
    role text NOT NULL CHECK(role IN ('admin','reviewer','auditor','verifier','agent')),
    agent uuid, digest text NOT NULL UNIQUE, revoked boolean NOT NULL DEFAULT false,
    created_at timestamptz DEFAULT now(), PRIMARY KEY(org,id),
    CHECK ((role='agent')=(agent IS NOT NULL)),
    FOREIGN KEY(org,agent) REFERENCES connected_agents(org,id)
);
CREATE TABLE IF NOT EXISTS policy_versions (
    org uuid, agent uuid, revision int, rules jsonb NOT NULL, created_at timestamptz DEFAULT now(),
    PRIMARY KEY(org,agent,revision), FOREIGN KEY(org,agent) REFERENCES connected_agents(org,id)
);
CREATE TABLE IF NOT EXISTS fleet_events (
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, org uuid REFERENCES organizations,
    actor text NOT NULL, action text NOT NULL, subject uuid, at timestamptz DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS events_org ON fleet_events(org,seq DESC);

CREATE TABLE IF NOT EXISTS spans (
    org uuid, id uuid, agent uuid NOT NULL, trace uuid NOT NULL, parent uuid,
    operation text NOT NULL, revision integer NOT NULL, version text,
    binding text NOT NULL, mode text NOT NULL, state text NOT NULL,
    decision jsonb NOT NULL, started_at timestamptz DEFAULT clock_timestamp(),
    expires_at timestamptz DEFAULT clock_timestamp()+interval '3 minutes',
    claimed_at timestamptz, ended_at timestamptz, outcome jsonb, verification text, evidence text,
    PRIMARY KEY(org,id), UNIQUE(org,id,trace),
    FOREIGN KEY(org,agent,revision) REFERENCES policy_versions(org,agent,revision),
    FOREIGN KEY(org,parent,trace) REFERENCES spans(org,id,trace)
);
CREATE INDEX IF NOT EXISTS spans_org ON spans(org,started_at DESC);
CREATE INDEX IF NOT EXISTS spans_by_agent ON spans(org,agent,started_at DESC);
CREATE TABLE IF NOT EXISTS review_votes (
    org uuid, span uuid, actor text, decision text NOT NULL, reason text NOT NULL,
    at timestamptz DEFAULT clock_timestamp(), PRIMARY KEY(org,span,actor),
    FOREIGN KEY(org,span) REFERENCES spans(org,id)
);
