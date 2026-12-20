-- Background outreach delivers the greeting once. The evaluator can retrieve
-- that same greeting on its first start call without adding another message.
ALTER TABLE conversations ADD COLUMN unread_opening boolean NOT NULL DEFAULT false;
