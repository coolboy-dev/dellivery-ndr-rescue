ALTER TABLE timeline ADD COLUMN public_message boolean NOT NULL DEFAULT false;
CREATE INDEX conversation_history ON timeline(conversation_id, seq);
