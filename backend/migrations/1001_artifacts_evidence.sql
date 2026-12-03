-- WP10: lookups the evidence store and artifact versioning use. Tables come from 0000.
CREATE INDEX artifacts_latest ON artifacts (user_id, artifact_id, version DESC);
CREATE INDEX excerpts_source ON excerpts (user_id, source_id);
