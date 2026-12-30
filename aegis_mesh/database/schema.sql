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
