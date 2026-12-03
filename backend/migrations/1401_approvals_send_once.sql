-- WP14: lookups the approval and send-once services use. Tables come from 0000.
CREATE INDEX approvals_fingerprint ON approvals (user_id, fingerprint, status);
CREATE INDEX send_records_approval ON send_records (user_id, approval_id);
