-- The context window reads a step's call count and last call time before every model call.
CREATE INDEX IF NOT EXISTS model_calls_step ON model_calls (user_id, run_id, step_id);
