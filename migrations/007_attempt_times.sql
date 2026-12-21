ALTER TABLE ndr_events ADD COLUMN attempted_at timestamptz;
ALTER TABLE conversations ADD COLUMN attempted_at timestamptz;
