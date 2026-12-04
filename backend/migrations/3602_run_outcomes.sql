-- REF28: a run ends with the status of its outcome: a blocked or partial run is not "done".
ALTER TABLE runs DROP CONSTRAINT IF EXISTS runs_status_check;
ALTER TABLE runs ADD CONSTRAINT runs_status_check
    CHECK (status IN ('running','paused','crashed','done','partial','blocked','failed','stopped'));
