-- WP21: change tracker and restart recovery. Uses existing tables (artifacts, step_records,
-- approvals, send_records, collection_versions, runs); nothing is created here.
-- run_checkpoints is not dropped: the thin path still uses it, and removing the CheckpointStore
-- port and PgCheckpointStore belongs to the integrator (see the PR description).
SELECT 1;
