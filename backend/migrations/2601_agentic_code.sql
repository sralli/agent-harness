-- REF26: who wrote the code of a skill step (model, script or fallback), and why a fallback ran.
ALTER TABLE step_records ADD COLUMN code_source text;
ALTER TABLE step_records ADD COLUMN fallback_reason text;
ALTER TABLE code_runs ADD COLUMN source text NOT NULL DEFAULT 'script';
ALTER TABLE code_runs ADD COLUMN attempt_n integer NOT NULL DEFAULT 1;
ALTER TABLE code_runs ADD COLUMN plan text;
ALTER TABLE code_runs ADD COLUMN fallback_reason text;
ALTER TABLE code_runs ADD COLUMN failed_checks jsonb NOT NULL DEFAULT '[]';
