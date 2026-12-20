ALTER TABLE `blocks` ADD `opens_at` text;--> statement-breakpoint
ALTER TABLE `blocks` ADD `accept_partial` integer DEFAULT 0 NOT NULL;--> statement-breakpoint
ALTER TABLE `submissions` ADD `protocol` text DEFAULT '[]' NOT NULL;