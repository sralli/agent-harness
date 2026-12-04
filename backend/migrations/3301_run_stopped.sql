-- A run the person stopped (or whose page closed) is not a crash: boot recovery leaves it alone.
ALTER TABLE runs DROP CONSTRAINT IF EXISTS runs_status_check;
ALTER TABLE runs ADD CONSTRAINT runs_status_check
    CHECK (status IN ('running','paused','crashed','done','failed','stopped'));
