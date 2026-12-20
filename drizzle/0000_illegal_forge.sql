CREATE TABLE `attendance` (
	`lesson_id` text NOT NULL,
	`user_id` text NOT NULL,
	`status` text NOT NULL,
	`arrived_at` text,
	PRIMARY KEY(`lesson_id`, `user_id`),
	FOREIGN KEY (`lesson_id`) REFERENCES `lessons`(`id`) ON UPDATE no action ON DELETE no action,
	FOREIGN KEY (`user_id`) REFERENCES `users`(`id`) ON UPDATE no action ON DELETE no action
);
--> statement-breakpoint
CREATE TABLE `blocks` (
	`id` text PRIMARY KEY NOT NULL,
	`lesson_id` text NOT NULL,
	`title` text NOT NULL,
	`is_open` integer DEFAULT 0 NOT NULL,
	`position` integer NOT NULL,
	FOREIGN KEY (`lesson_id`) REFERENCES `lessons`(`id`) ON UPDATE no action ON DELETE no action
);
--> statement-breakpoint
CREATE INDEX `idx_blocks_lesson_id` ON `blocks` (`lesson_id`);--> statement-breakpoint
CREATE TABLE `enrollments` (
	`lesson_id` text NOT NULL,
	`user_id` text NOT NULL,
	PRIMARY KEY(`lesson_id`, `user_id`),
	FOREIGN KEY (`lesson_id`) REFERENCES `lessons`(`id`) ON UPDATE no action ON DELETE no action,
	FOREIGN KEY (`user_id`) REFERENCES `users`(`id`) ON UPDATE no action ON DELETE no action
);
--> statement-breakpoint
CREATE INDEX `idx_enrollments_user_id` ON `enrollments` (`user_id`);--> statement-breakpoint
CREATE TABLE `grades` (
	`lesson_id` text NOT NULL,
	`user_id` text NOT NULL,
	`value` integer NOT NULL,
	`comment` text DEFAULT '' NOT NULL,
	PRIMARY KEY(`lesson_id`, `user_id`),
	FOREIGN KEY (`lesson_id`) REFERENCES `lessons`(`id`) ON UPDATE no action ON DELETE no action,
	FOREIGN KEY (`user_id`) REFERENCES `users`(`id`) ON UPDATE no action ON DELETE no action
);
--> statement-breakpoint
CREATE TABLE `lessons` (
	`id` text PRIMARY KEY NOT NULL,
	`title` text NOT NULL,
	`starts_at` text NOT NULL,
	`duration` integer DEFAULT 90 NOT NULL,
	`location` text NOT NULL,
	`type` text DEFAULT 'regular' NOT NULL,
	`has_test` integer DEFAULT 0 NOT NULL,
	`percent_grade` integer DEFAULT 0 NOT NULL,
	`outside_penalty` integer DEFAULT 0 NOT NULL,
	`attempt_penalty` integer DEFAULT 0 NOT NULL
);
--> statement-breakpoint
CREATE INDEX `idx_lessons_starts_at` ON `lessons` (`starts_at`);--> statement-breakpoint
CREATE TABLE `steps` (
	`id` text PRIMARY KEY NOT NULL,
	`block_id` text NOT NULL,
	`type` text NOT NULL,
	`title` text NOT NULL,
	`content` text DEFAULT '' NOT NULL,
	`answer` text DEFAULT '' NOT NULL,
	`tests` text DEFAULT '[]' NOT NULL,
	`file_key` text,
	`file_name` text,
	`position` integer NOT NULL,
	FOREIGN KEY (`block_id`) REFERENCES `blocks`(`id`) ON UPDATE no action ON DELETE no action
);
--> statement-breakpoint
CREATE INDEX `idx_steps_block_id` ON `steps` (`block_id`);--> statement-breakpoint
CREATE TABLE `submissions` (
	`id` text PRIMARY KEY NOT NULL,
	`step_id` text NOT NULL,
	`user_id` text NOT NULL,
	`answer` text NOT NULL,
	`status` text NOT NULL,
	`feedback` text DEFAULT '' NOT NULL,
	`attempt` integer NOT NULL,
	`created_at` text NOT NULL,
	`penalty` integer DEFAULT 0 NOT NULL,
	FOREIGN KEY (`step_id`) REFERENCES `steps`(`id`) ON UPDATE no action ON DELETE no action,
	FOREIGN KEY (`user_id`) REFERENCES `users`(`id`) ON UPDATE no action ON DELETE no action
);
--> statement-breakpoint
CREATE INDEX `idx_submissions_step_user` ON `submissions` (`step_id`,`user_id`);--> statement-breakpoint
CREATE TABLE `users` (
	`id` text PRIMARY KEY NOT NULL,
	`first_name` text NOT NULL,
	`last_name` text NOT NULL,
	`role` text NOT NULL,
	`created_at` text NOT NULL
);
