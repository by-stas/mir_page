CREATE TABLE recovery_codes (
 user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
 digest TEXT NOT NULL UNIQUE,
 expires_at TEXT NOT NULL
);
--> statement-breakpoint
CREATE TABLE recovery_limits (
 bucket TEXT PRIMARY KEY,
 attempts INTEGER NOT NULL,
 expires_at TEXT NOT NULL
);
