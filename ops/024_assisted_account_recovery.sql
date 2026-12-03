ALTER TABLE px_users ADD COLUMN IF NOT EXISTS recovery_digest VARCHAR(64);
ALTER TABLE px_users ADD COLUMN IF NOT EXISTS recovery_expires_at VARCHAR(64);
CREATE UNIQUE INDEX IF NOT EXISTS px_users_recovery_digest ON px_users(recovery_digest);
