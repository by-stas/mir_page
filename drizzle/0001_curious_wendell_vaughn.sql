CREATE TABLE `courses` (
	`id` text PRIMARY KEY NOT NULL,
	`title` text NOT NULL,
	`description` text DEFAULT '' NOT NULL,
	`created_at` text NOT NULL
);
--> statement-breakpoint
ALTER TABLE `lessons` ADD `course_id` text REFERENCES courses(id);--> statement-breakpoint
CREATE INDEX `idx_lessons_course_id` ON `lessons` (`course_id`);--> statement-breakpoint
ALTER TABLE `steps` ADD `options` text DEFAULT '[]' NOT NULL;