CREATE TABLE notifications (id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), title TEXT NOT NULL, body TEXT NOT NULL, href TEXT NOT NULL, created_at TEXT NOT NULL, read_at TEXT);
--> statement-breakpoint
CREATE INDEX notifications_user_created ON notifications(user_id,created_at DESC);
