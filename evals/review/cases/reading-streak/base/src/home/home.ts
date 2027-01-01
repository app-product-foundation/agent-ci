import type { ReadingSession } from "../reading/session";
import type { User } from "../users/user";

export function homeModel(user: User, sessions: ReadingSession[]) {
  return {
    greeting: `Hello ${user.name}`,
    minutes: sessions.reduce((sum, session) => sum + session.minutes, 0),
  };
}
