CREATE TABLE `workspace` (
	`id` text PRIMARY KEY NOT NULL,
	`revision` integer NOT NULL,
	`op` text NOT NULL,
	`box` text NOT NULL,
	`iv` text NOT NULL,
	`updated` integer NOT NULL
);
