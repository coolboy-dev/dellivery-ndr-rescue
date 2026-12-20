ALTER TABLE ndr_events ADD COLUMN preferred text NOT NULL DEFAULT 'en';
ALTER TABLE ndr_events ADD COLUMN contact_ref text;
ALTER TABLE conversations DROP CONSTRAINT conversations_phase_check;
ALTER TABLE conversations
    ADD CHECK (phase IN ('collect','confirm','verifying','review','booked','resolved','closed','handoff')),
    ADD COLUMN reason text NOT NULL DEFAULT 'CUSTOMER_NOT_REACHABLE',
    ADD COLUMN language text NOT NULL DEFAULT 'en',
    ADD COLUMN contact_ref text,
    ADD COLUMN kind text,
    ADD COLUMN details jsonb NOT NULL DEFAULT '{}',
    ADD COLUMN chat_id uuid UNIQUE NOT NULL DEFAULT gen_random_uuid(),
    ADD COLUMN opened_at timestamptz NOT NULL DEFAULT now(),
    ADD COLUMN resolved_at timestamptz,
    ADD COLUMN remind_at timestamptz,
    ADD COLUMN reminded_at timestamptz,
    ADD COLUMN owned boolean NOT NULL DEFAULT false;

UPDATE conversations c SET contact_ref=awb,
    opened_at=coalesce((SELECT min(occurred_at) FROM timeline WHERE conversation_id=c.id),now()),
    kind=CASE WHEN delivery_day IS NOT NULL THEN 'reattempt' END;
UPDATE conversations c SET resolved_at=(SELECT max(occurred_at) FROM timeline
    WHERE conversation_id=c.id AND actor='tms') WHERE phase='booked';
ALTER TABLE conversations ALTER COLUMN contact_ref SET NOT NULL;
CREATE INDEX due_reminders ON conversations(remind_at) WHERE remind_at IS NOT NULL;
CREATE INDEX tenant_cases ON conversations(tenant, opened_at DESC);

CREATE TABLE suppressions (
    tenant text NOT NULL,
    contact_ref text NOT NULL,
    action_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    verified boolean NOT NULL DEFAULT false,
    PRIMARY KEY(tenant, contact_ref)
);
INSERT INTO suppressions (tenant,contact_ref)
    SELECT DISTINCT tenant,contact_ref FROM conversations WHERE stopped;
