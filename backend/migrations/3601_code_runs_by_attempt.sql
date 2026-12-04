-- REF28: a code run is one attempt of a step. The same code written in two attempts, or a
-- fallback script equal to the model's code, no longer overwrites the earlier row.
ALTER TABLE code_runs DROP CONSTRAINT code_runs_pkey;
ALTER TABLE code_runs ADD PRIMARY KEY (step_id, code_hash, attempt_n);
