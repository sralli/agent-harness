-- Baseline schema for every table in architecture section 4.
-- Other packages add columns in their own migrations. Every person-owned row has user_id.

CREATE TABLE users (
    user_id text PRIMARY KEY,
    email text NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE sessions (
    thread_id text PRIMARY KEY,
    user_id text NOT NULL,
    agent text NOT NULL
);

CREATE TABLE step_records (
    step_id text PRIMARY KEY,
    run_id text NOT NULL,
    user_id text NOT NULL,
    agent text NOT NULL,
    phase text NOT NULL,
    skill text,
    status text NOT NULL CHECK (status IN
        ('done','running','blocked','stale','waiting','partial','failed')),
    blocker text,
    input_versions jsonb NOT NULL DEFAULT '[]',
    outputs jsonb NOT NULL DEFAULT '[]',
    next_action text,
    attempt integer NOT NULL DEFAULT 1,
    seq bigserial
);
CREATE INDEX step_records_run ON step_records (user_id, run_id, seq);

CREATE TABLE code_runs (
    code_hash text NOT NULL,
    step_id text NOT NULL,
    user_id text NOT NULL,
    code text NOT NULL,
    calls jsonb NOT NULL DEFAULT '[]',
    result text,
    error text,
    PRIMARY KEY (step_id, code_hash)
);

CREATE TABLE tool_calls (
    call_key text PRIMARY KEY,
    step_id text NOT NULL,
    user_id text NOT NULL,
    tool text NOT NULL,
    args_hash text NOT NULL,
    outcome jsonb NOT NULL,
    attempt integer NOT NULL DEFAULT 1,
    error text
);

CREATE TABLE model_calls (
    call_key text PRIMARY KEY,
    step_id text NOT NULL,
    user_id text NOT NULL,
    purpose text NOT NULL,
    mode text NOT NULL,
    model text NOT NULL,
    output jsonb NOT NULL
);

CREATE TABLE artifacts (
    artifact_id text NOT NULL,
    version integer NOT NULL,
    kind text NOT NULL,
    user_id text NOT NULL,
    content text NOT NULL,
    content_hash text NOT NULL,
    status text NOT NULL DEFAULT 'current' CHECK (status IN ('current','stale')),
    inputs jsonb NOT NULL DEFAULT '[]',
    PRIMARY KEY (artifact_id, version)
);
CREATE INDEX artifacts_user ON artifacts (user_id);

CREATE TABLE collection_versions (
    collection text NOT NULL,
    version integer NOT NULL,
    members_hash text NOT NULL,
    PRIMARY KEY (collection, version)
);

CREATE TABLE sources (
    source_id text PRIMARY KEY,
    user_id text NOT NULL,
    url text NOT NULL,
    content_hash text NOT NULL,
    fetched jsonb NOT NULL
);

CREATE TABLE excerpts (
    excerpt_id text PRIMARY KEY,
    user_id text NOT NULL,
    source_id text NOT NULL REFERENCES sources (source_id),
    quote text NOT NULL
);

CREATE TABLE findings (
    finding_id text PRIMARY KEY,
    user_id text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('fact','vendor_claim','inference','unknown')),
    statement text NOT NULL,
    excerpt_ids jsonb NOT NULL DEFAULT '[]'
);

CREATE TABLE approvals (
    approval_id text PRIMARY KEY,
    user_id text NOT NULL,
    action jsonb NOT NULL,
    fingerprint text NOT NULL,
    packet_ref text NOT NULL,
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','approved','rejected','cancelled'))
);

CREATE TABLE send_records (
    send_key text PRIMARY KEY,
    user_id text NOT NULL,
    approval_id text NOT NULL,
    status text NOT NULL CHECK (status IN ('intent','sent','unknown')),
    delivery_id text
);

CREATE TABLE selections (
    selection_id text NOT NULL,
    version integer NOT NULL,
    user_id text NOT NULL,
    candidates jsonb NOT NULL,
    PRIMARY KEY (selection_id, version)
);

CREATE TABLE form_fields (
    form_id text NOT NULL,
    user_id text NOT NULL,
    name text NOT NULL,
    value jsonb NOT NULL,
    status text NOT NULL CHECK (status IN ('complete','missing','needs_counsel')),
    PRIMARY KEY (form_id, name)
);

CREATE TABLE counsel_packets (
    packet_id text NOT NULL,
    version integer NOT NULL,
    user_id text NOT NULL,
    candidate text NOT NULL,
    readiness jsonb NOT NULL DEFAULT '{}',
    PRIMARY KEY (packet_id, version)
);

-- Spine checkpoint: where a run resumes. LangGraph's own checkpoint tables are created by
-- AsyncPostgresSaver.setup() when the loop package lands.
CREATE TABLE run_checkpoints (
    run_id text PRIMARY KEY,
    user_id text NOT NULL,
    next_index integer NOT NULL,
    state jsonb NOT NULL DEFAULT '{}'
);
