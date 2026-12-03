-- REF6: the execution mode (code or tools) is recorded on the run and on every step record.
ALTER TABLE runs ADD COLUMN mode text NOT NULL DEFAULT 'code';
ALTER TABLE step_records ADD COLUMN mode text NOT NULL DEFAULT 'code';
