-- Integrator migration (not a package migration): per-user sources, fixing INT #28.
-- source_id is a hash of the URL with no user in it, so two users fetching the same page
-- share a source_id. Key sources by (user_id, source_id) and make the excerpts FK match.
-- Constraint names are Postgres defaults for the 0000_spine.sql tables.

ALTER TABLE excerpts DROP CONSTRAINT excerpts_source_id_fkey;
ALTER TABLE sources DROP CONSTRAINT sources_pkey;
ALTER TABLE sources ADD PRIMARY KEY (user_id, source_id);
ALTER TABLE excerpts
    ADD CONSTRAINT excerpts_source_fkey
    FOREIGN KEY (user_id, source_id) REFERENCES sources (user_id, source_id);
