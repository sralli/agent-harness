-- REF23: a person's chats. `sessions` becomes the thread list: a title, timestamps and a soft
-- delete (`deleted_at` hides a thread from its owner's list; runs, artifacts and the audit trail
-- stay). `thread_turns` keeps what each run showed in the chat (the person's message, the
-- assistant's reply and the cards), so a reload or a switch to a past chat shows the whole
-- conversation. Existing threads have no stored message, so they read "New chat" until renamed.
ALTER TABLE sessions ADD COLUMN title text;
ALTER TABLE sessions ADD COLUMN created_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE sessions ADD COLUMN updated_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE sessions ADD COLUMN deleted_at timestamptz;

UPDATE sessions s
SET created_at = r.first_at, updated_at = r.last_at
FROM (
    SELECT thread_id, user_id, min(created_at) AS first_at, max(updated_at) AS last_at
    FROM runs GROUP BY thread_id, user_id
) r
WHERE r.thread_id = s.thread_id AND r.user_id = s.user_id;

CREATE INDEX sessions_user_updated ON sessions (user_id, updated_at DESC);

CREATE TABLE thread_turns (
    seq bigserial PRIMARY KEY,
    run_id text NOT NULL UNIQUE,
    thread_id text NOT NULL,
    user_id uuid NOT NULL,
    user_message_id text NOT NULL,
    user_text text NOT NULL,
    items jsonb NOT NULL DEFAULT '[]',
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL
);
CREATE INDEX thread_turns_user ON thread_turns (user_id, thread_id, seq);

-- A thread whose first run left a stored message takes its title from it (none do yet).
UPDATE sessions s
SET title = left(trim(regexp_replace(t.user_text, '\s+', ' ', 'g')), 60)
FROM (
    SELECT DISTINCT ON (thread_id, user_id) thread_id, user_id, user_text
    FROM thread_turns ORDER BY thread_id, user_id, seq
) t
WHERE t.thread_id = s.thread_id AND t.user_id = s.user_id AND s.title IS NULL;
