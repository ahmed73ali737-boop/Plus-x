-- Additive: existing closed tickets remain unrated until their requester acts.
CREATE TABLE IF NOT EXISTS px_tenant_support_ratings (
    ticket_id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL,
    author_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    ticket_revision INTEGER NOT NULL CHECK (ticket_revision > 0),
    score INTEGER NOT NULL CHECK (score >= 1 AND score <= 5),
    comment VARCHAR(1000) NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    FOREIGN KEY (tenant_id,ticket_id) REFERENCES px_tenant_support_tickets(tenant_id,id)
);
