-- WP05: look up a code run by its hash alone (replay and the Activity view).
CREATE INDEX code_runs_hash ON code_runs (code_hash);
