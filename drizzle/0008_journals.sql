ALTER TABLE lessons ADD COLUMN attendance_enabled INTEGER NOT NULL DEFAULT 1 CHECK(attendance_enabled IN (0,1));
--> statement-breakpoint
ALTER TABLE lessons ADD COLUMN grade_mode TEXT NOT NULL DEFAULT 'points' CHECK(grade_mode IN ('points','percent','school','none'));
--> statement-breakpoint
UPDATE lessons SET grade_mode='percent' WHERE percent_grade=1;
--> statement-breakpoint
CREATE TABLE school_grades (
 lesson_id TEXT NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,
 user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 value TEXT CHECK(value IS NULL OR value IN ('5+','5','5-','4+','4','4-','3+','3','3-','2+','2','2-')),
 comment TEXT NOT NULL DEFAULT '', PRIMARY KEY(lesson_id,user_id)
);
