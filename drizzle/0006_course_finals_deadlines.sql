ALTER TABLE blocks ADD COLUMN closes_at TEXT;
--> statement-breakpoint
CREATE TABLE course_grades (
 course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
 user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 value INTEGER CHECK(value IS NULL OR value BETWEEN 0 AND 100),
 comment TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL,
 updated_by TEXT NOT NULL REFERENCES users(id), PRIMARY KEY(course_id,user_id)
);
