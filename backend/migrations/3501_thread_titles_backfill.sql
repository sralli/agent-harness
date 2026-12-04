-- REF24: chats started before the threads migration (3401) have no stored message in
-- `thread_turns`, so they read "New chat". Their first message still exists in the run's
-- LangGraph checkpoint (the loop state keeps `message`), so a chat with no title takes its title
-- from the first run that has one. The checkpoint tables are created by the app on first start;
-- a database that has not run the app yet has nothing to read, so the step is skipped there.
DO $$
BEGIN
    IF to_regclass('public.checkpoints') IS NOT NULL THEN
        UPDATE sessions s
        SET title = left(trim(regexp_replace(m.message, '\s+', ' ', 'g')), 60)
        FROM (
            SELECT DISTINCT ON (r.thread_id, r.user_id)
                   r.thread_id, r.user_id,
                   c.checkpoint -> 'channel_values' ->> 'message' AS message
            FROM runs r
            JOIN checkpoints c ON c.thread_id = r.run_id
            WHERE coalesce(trim(c.checkpoint -> 'channel_values' ->> 'message'), '') <> ''
            ORDER BY r.thread_id, r.user_id, r.created_at, c.checkpoint_id
        ) m
        WHERE m.thread_id = s.thread_id AND m.user_id = s.user_id
          AND s.title IS NULL AND trim(coalesce(m.message, '')) <> '';
    END IF;
END $$;
