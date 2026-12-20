CREATE TABLE course_members (course_id TEXT NOT NULL REFERENCES courses(id), user_id TEXT NOT NULL REFERENCES users(id), joined_at TEXT NOT NULL, PRIMARY KEY(course_id,user_id));
--> statement-breakpoint
CREATE VIEW effective_enrollments AS SELECT lesson_id,user_id FROM enrollments UNION SELECT l.id,m.user_id FROM lessons l JOIN course_members m ON m.course_id=l.course_id;
--> statement-breakpoint
CREATE TABLE chat_rooms (id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('direct','group')), title TEXT NOT NULL, direct_key TEXT UNIQUE, creator_id TEXT NOT NULL REFERENCES users(id), created_at TEXT NOT NULL);
--> statement-breakpoint
CREATE TABLE chat_members (room_id TEXT NOT NULL REFERENCES chat_rooms(id), user_id TEXT NOT NULL REFERENCES users(id), PRIMARY KEY(room_id,user_id));
--> statement-breakpoint
CREATE TABLE chat_messages (seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE, room_id TEXT NOT NULL REFERENCES chat_rooms(id), sender_id TEXT NOT NULL REFERENCES users(id), body TEXT NOT NULL, client_id TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(sender_id,client_id));
--> statement-breakpoint
CREATE INDEX chat_messages_room_seq ON chat_messages(room_id,seq);
--> statement-breakpoint
CREATE TABLE chat_files (id TEXT PRIMARY KEY, room_id TEXT NOT NULL REFERENCES chat_rooms(id), owner_id TEXT NOT NULL REFERENCES users(id), message_id TEXT REFERENCES chat_messages(id), name TEXT NOT NULL, mime TEXT NOT NULL, size INTEGER NOT NULL, created_at TEXT NOT NULL);
