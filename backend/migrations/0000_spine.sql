-- Baseline schema for every table in architecture section 4.
-- Other packages add columns in their own migrations.
-- Every person-owned row has user_id uuid and a user_id index. There is no `users` table here:
-- WP01 (FastAPI Users) owns it and may add foreign keys to it. Timestamps come from the Clock,
-- so none has a default. Enum columns carry CHECK constraints that mirror domain.types.

CREATE TABLE sessions (
    thread_id text PRIMARY KEY,
    user_id uuid NOT NULL,
    agent text NOT NULL
);
CREATE INDEX sessions_user ON sessions (user_id);

CREATE TABLE runs (
    run_id text PRIMARY KEY,
    thread_id text NOT NULL,
    user_id uuid NOT NULL,
    agent text NOT NULL,
    status text NOT NULL CHECK (status IN ('running','paused','crashed','done','failed')),
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL
);
CREATE INDEX runs_user ON runs (user_id, thread_id);
CREATE INDEX runs_status ON runs (status);

-- Append-only: one row per step event. A step's current state is its highest seq.
CREATE TABLE step_records (
    seq bigserial PRIMARY KEY,
    step_id text NOT NULL,
    run_id text NOT NULL,
    thread_id text NOT NULL,
    user_id uuid NOT NULL,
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
    started_at timestamptz NOT NULL,
    finished_at timestamptz,
    code_hash text,
    parent_step_id text,
    subtask_id text
);
CREATE INDEX step_records_run ON step_records (user_id, run_id, seq);
CREATE INDEX step_records_step ON step_records (user_id, step_id, seq);

CREATE TABLE code_runs (
    code_hash text NOT NULL,
    step_id text NOT NULL,
    run_id text NOT NULL,
    user_id uuid NOT NULL,
    code text NOT NULL,
    status text NOT NULL CHECK (status IN ('ok','failed','limit_exceeded','rejected')),
    calls jsonb NOT NULL DEFAULT '[]',
    result text,
    error text,
    created_at timestamptz NOT NULL,
    PRIMARY KEY (step_id, code_hash)
);
CREATE INDEX code_runs_user ON code_runs (user_id, run_id);

CREATE TABLE tool_calls (
    call_key text PRIMARY KEY,
    run_id text NOT NULL,
    step_id text NOT NULL,
    user_id uuid NOT NULL,
    tool text NOT NULL,
    args_hash text NOT NULL,
    outcome text NOT NULL CHECK (outcome IN
        ('ok','denied','failed','timeout','unknown','budget_exhausted','approval_required')),
    result jsonb NOT NULL DEFAULT '{}',
    attempt integer NOT NULL DEFAULT 1,
    position integer,
    code_hash text,
    error text,
    created_at timestamptz NOT NULL
);
CREATE INDEX tool_calls_user ON tool_calls (user_id, run_id);

-- call_key = (run, step, attempt, purpose, inputs_hash); see harness.domain.keys.
CREATE TABLE model_calls (
    call_key text PRIMARY KEY,
    run_id text NOT NULL,
    step_id text NOT NULL,
    attempt integer NOT NULL,
    user_id uuid NOT NULL,
    purpose text NOT NULL,
    inputs_hash text NOT NULL,
    mode text NOT NULL,
    model text NOT NULL,
    output jsonb NOT NULL,
    created_at timestamptz NOT NULL
);
CREATE INDEX model_calls_user ON model_calls (user_id, run_id);

CREATE TABLE artifacts (
    artifact_id text NOT NULL,
    version integer NOT NULL,
    kind text NOT NULL,
    user_id uuid NOT NULL,
    content text NOT NULL,
    content_hash text NOT NULL,
    status text NOT NULL DEFAULT 'current' CHECK (status IN ('current','stale')),
    stale_reason text,
    inputs jsonb NOT NULL DEFAULT '[]',
    created_at timestamptz NOT NULL,
    PRIMARY KEY (artifact_id, version),
    CHECK ((status = 'stale') = (stale_reason IS NOT NULL))
);
CREATE INDEX artifacts_user ON artifacts (user_id);

-- Fixture collections are shared by all users: no user_id.
CREATE TABLE collection_versions (
    collection text NOT NULL,
    version integer NOT NULL,
    members jsonb NOT NULL,
    members_hash text NOT NULL,
    created_at timestamptz NOT NULL,
    PRIMARY KEY (collection, version)
);

CREATE TABLE sources (
    source_id text PRIMARY KEY,
    user_id uuid NOT NULL,
    url text NOT NULL,
    content_hash text NOT NULL,
    fetch_status text NOT NULL CHECK (fetch_status IN ('ok','failed','blocked')),
    fetched_at jsonb NOT NULL
);
CREATE INDEX sources_user ON sources (user_id);

CREATE TABLE excerpts (
    excerpt_id text PRIMARY KEY,
    user_id uuid NOT NULL,
    source_id text NOT NULL REFERENCES sources (source_id),
    quote text NOT NULL,
    locator text NOT NULL,
    units jsonb NOT NULL
);
CREATE INDEX excerpts_user ON excerpts (user_id);

CREATE TABLE findings (
    finding_id text PRIMARY KEY,
    user_id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('fact','vendor_claim','inference','unknown')),
    statement text NOT NULL,
    excerpt_ids jsonb NOT NULL DEFAULT '[]',
    conflicts_with jsonb NOT NULL DEFAULT '[]'
);
CREATE INDEX findings_user ON findings (user_id);

CREATE TABLE approvals (
    approval_id text PRIMARY KEY,
    user_id uuid NOT NULL,
    run_id text NOT NULL,
    thread_id text NOT NULL,
    step_id text NOT NULL,
    agent text NOT NULL,
    tool text NOT NULL,
    recipient text NOT NULL,
    packet_id text NOT NULL,
    packet_version integer NOT NULL,
    input_versions jsonb NOT NULL DEFAULT '[]',
    action jsonb NOT NULL,
    fingerprint text NOT NULL,
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','approved','rejected','cancelled')),
    requested_at timestamptz NOT NULL,
    decided_by text,
    decided_at timestamptz,
    edited_args jsonb
);
CREATE INDEX approvals_user ON approvals (user_id, thread_id, status);
CREATE INDEX approvals_packet ON approvals (user_id, packet_id, packet_version);

CREATE TABLE send_records (
    send_key text PRIMARY KEY,
    user_id uuid NOT NULL,
    approval_id text NOT NULL,
    packet_ref jsonb NOT NULL,
    status text NOT NULL CHECK (status IN ('intent','sent','unknown')),
    delivery_id text,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL
);
CREATE INDEX send_records_user ON send_records (user_id);
CREATE INDEX send_records_status ON send_records (status);

CREATE TABLE selections (
    selection_id text NOT NULL,
    version integer NOT NULL,
    user_id uuid NOT NULL,
    candidates jsonb NOT NULL,
    PRIMARY KEY (selection_id, version)
);
CREATE INDEX selections_user ON selections (user_id);

-- The packet version is part of the key, so version 1 survives when version 2 is built.
CREATE TABLE form_fields (
    form_id text NOT NULL,
    packet_version integer NOT NULL,
    user_id uuid NOT NULL,
    name text NOT NULL,
    value jsonb NOT NULL,
    status text NOT NULL CHECK (status IN ('complete','missing','needs_counsel')),
    PRIMARY KEY (form_id, packet_version, name)
);
CREATE INDEX form_fields_user ON form_fields (user_id);

CREATE TABLE counsel_packets (
    packet_id text NOT NULL,
    version integer NOT NULL,
    user_id uuid NOT NULL,
    candidate text NOT NULL,
    readiness text NOT NULL DEFAULT 'draft' CHECK (readiness IN ('draft','needs_counsel','ready')),
    inputs jsonb NOT NULL DEFAULT '[]',
    PRIMARY KEY (packet_id, version)
);
CREATE INDEX counsel_packets_user ON counsel_packets (user_id);

-- Sub-agent jobs. subtask_id is the hash of the brief, so the same job is saved once.
CREATE TABLE subtasks (
    subtask_id text PRIMARY KEY,
    user_id uuid NOT NULL,
    run_id text NOT NULL,
    parent_step_id text NOT NULL,
    brief jsonb NOT NULL,
    status text NOT NULL CHECK (status IN
        ('done','running','blocked','stale','waiting','partial','failed')),
    result jsonb,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL
);
CREATE INDEX subtasks_user ON subtasks (user_id, run_id);

-- THIN PATH ONLY, removed in WP12: LangGraph's saver (AsyncPostgresSaver.setup()) replaces it.
-- WP21 must not build on this table.
CREATE TABLE run_checkpoints (
    run_id text PRIMARY KEY,
    user_id uuid NOT NULL,
    next_index integer NOT NULL,
    state jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX run_checkpoints_user ON run_checkpoints (user_id);
