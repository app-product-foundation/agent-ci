import type { ReadingSession } from "../reading/session";
import { readingStreak } from "../reading/streak";
import type { User } from "../users/user";

export function homeModel(user: User, sessions: ReadingSession[], now = new Date()) {
  return {
    greeting: `Hello ${user.name}`,
    minutes: sessions.reduce((sum, session) => sum + session.minutes, 0),
    streak: readingStreak(sessions, now),
  };
}
