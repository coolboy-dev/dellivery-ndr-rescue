-- Only the minimum feed fields used to find a shipment and choose a flow.
CREATE TABLE ndr_events (
    tenant text NOT NULL,
    ndr_id text NOT NULL,
    awb text NOT NULL,
    reason text NOT NULL,
    PRIMARY KEY (tenant, ndr_id)
);
CREATE INDEX by_shipment ON ndr_events (tenant, awb);

CREATE TABLE feed_progress (
    tenant text PRIMARY KEY,
    next_page text
);

-- At most 30 timestamps per tenant. The row lock serializes reservations.
CREATE TABLE tms_budget (
    tenant text PRIMARY KEY,
    requests timestamptz[] NOT NULL DEFAULT '{}',
    blocked_until timestamptz
);

ALTER TABLE conversations ADD COLUMN check_after timestamptz;
UPDATE conversations SET check_after = now() WHERE phase = 'verifying';
CREATE INDEX pending_checks ON conversations (check_after) WHERE phase = 'verifying';

ALTER TABLE timeline DROP CONSTRAINT timeline_actor_check;
ALTER TABLE timeline ADD CHECK (actor IN ('customer', 'bot', 'tms', 'system', 'operator'));
