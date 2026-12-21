-- Stable per-key aliases are used by the existing tenant-scoped tables.
CREATE TABLE sandbox_credentials (
    tenant text PRIMARY KEY,
    ciphertext bytea NOT NULL,
    expires_at timestamptz NOT NULL
);
ALTER TABLE ndr_events ADD COLUMN city text;
ALTER TABLE conversations ADD COLUMN city text;
