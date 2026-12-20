CREATE TABLE conversations (
    id uuid PRIMARY KEY,
    tenant text NOT NULL,
    ndr_id text NOT NULL,
    awb text NOT NULL,
    phase text NOT NULL CHECK (phase IN
        ('collect', 'confirm', 'verifying', 'review', 'booked')),
    stopped boolean NOT NULL DEFAULT false,
    delivery_day date,
    slot text CHECK (slot IN ('morning', 'afternoon', 'evening')),
    action_id uuid UNIQUE,
    UNIQUE (tenant, ndr_id)
);

CREATE TABLE timeline (
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id uuid NOT NULL REFERENCES conversations(id),
    occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    actor text NOT NULL CHECK (actor IN ('customer', 'bot', 'tms', 'system')),
    detail text NOT NULL
);
