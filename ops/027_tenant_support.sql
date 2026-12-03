CREATE TABLE IF NOT EXISTS px_tenant_support_tickets (
 id VARCHAR(64) PRIMARY KEY, tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
 requester_id VARCHAR(64) NOT NULL REFERENCES px_users(id), assignee_id VARCHAR(64) REFERENCES px_users(id),
 assignee_joined_at VARCHAR(64),
 kind VARCHAR(20) NOT NULL CHECK (kind IN ('complaint','suggestion','request')), subject VARCHAR(160) NOT NULL,
 state VARCHAR(20) NOT NULL CHECK (state IN ('open','pending','closed')), revision INTEGER NOT NULL CHECK (revision > 0),
 request_key VARCHAR(96) NOT NULL, request_hash VARCHAR(64) NOT NULL,
 created_at VARCHAR(64) NOT NULL, updated_at VARCHAR(64) NOT NULL,
 UNIQUE (tenant_id,id), UNIQUE (tenant_id,requester_id,request_key)
);
CREATE INDEX IF NOT EXISTS px_support_requester ON px_tenant_support_tickets (tenant_id,requester_id,created_at);
CREATE INDEX IF NOT EXISTS px_support_assignee ON px_tenant_support_tickets (tenant_id,assignee_id,created_at);
CREATE TABLE IF NOT EXISTS px_tenant_support_messages (
 id VARCHAR(64) PRIMARY KEY, tenant_id VARCHAR(64) NOT NULL, ticket_id VARCHAR(64) NOT NULL,
 author_id VARCHAR(64) NOT NULL REFERENCES px_users(id), body TEXT NOT NULL, request_key VARCHAR(96) NOT NULL,
 created_at VARCHAR(64) NOT NULL, FOREIGN KEY (tenant_id,ticket_id) REFERENCES px_tenant_support_tickets(tenant_id,id),
 UNIQUE (ticket_id,author_id,request_key)
);
CREATE INDEX IF NOT EXISTS px_support_messages_by_ticket ON px_tenant_support_messages (tenant_id,ticket_id,created_at);
CREATE TABLE IF NOT EXISTS px_tenant_support_events (
 id VARCHAR(64) PRIMARY KEY, tenant_id VARCHAR(64) NOT NULL, ticket_id VARCHAR(64) NOT NULL,
 actor_id VARCHAR(64) NOT NULL REFERENCES px_users(id), revision INTEGER NOT NULL, from_state VARCHAR(20),
 to_state VARCHAR(20) NOT NULL, from_assignee VARCHAR(64), to_assignee VARCHAR(64), at VARCHAR(64) NOT NULL,
 FOREIGN KEY (tenant_id,ticket_id) REFERENCES px_tenant_support_tickets(tenant_id,id), UNIQUE (ticket_id,revision)
);
