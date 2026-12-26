-- The TMS names the D2C brand on each NDR. Brand policy (tone, actions, languages) keys on it.
ALTER TABLE ndr_events ADD COLUMN brand text;
ALTER TABLE conversations ADD COLUMN brand text;
