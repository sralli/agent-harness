-- WP12: parent loop. LangGraph's AsyncPostgresSaver creates and migrates its own checkpoint
-- tables (saver.setup()), so nothing is created here.
-- run_checkpoints (thin path) is dropped by the integrator in the same change that deletes
-- ThinPath, PgCheckpointStore and the CheckpointStore port; dropping it earlier breaks them.
SELECT 1;
