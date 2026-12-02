ALTER TABLE px_sessions ADD COLUMN IF NOT EXISTS absolute_expires_at VARCHAR(64);
ALTER TABLE px_sessions ADD COLUMN IF NOT EXISTS idle_timeout_seconds INTEGER;
