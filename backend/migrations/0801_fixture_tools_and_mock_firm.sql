-- WP08: the mock patent firm's own storage. It lives outside the harness, so it has no user_id:
-- the firm knows send keys, not people. One delivery per send key; every attempt is logged.

CREATE TABLE firm_deliveries (
    send_key text PRIMARY KEY,
    delivery_id text NOT NULL UNIQUE,
    recipient text NOT NULL,
    packet_id text NOT NULL,
    packet_version integer NOT NULL,
    body text NOT NULL,
    received_at timestamptz NOT NULL
);

CREATE TABLE firm_attempts (
    attempt_id bigserial PRIMARY KEY,
    send_key text NOT NULL,
    attempted_at timestamptz NOT NULL
);
CREATE INDEX firm_attempts_key ON firm_attempts (send_key);
