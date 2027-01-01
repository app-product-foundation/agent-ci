import { sessionLifetime } from "./lifetime";

export interface Session {
  id: string;
  userId: string;
  remember: boolean;
  expiresAt: number;
}

export class SessionStore {
  private readonly sessions = new Map<string, Session>();

  create(id: string, userId: string, remember: boolean, now = Date.now()): Session {
    const session = { id, userId, remember, expiresAt: now + sessionLifetime(remember) * 1000 };
    this.sessions.set(id, session);
    return session;
  }

  touch(id: string, now = Date.now()): Session | undefined {
    const session = this.sessions.get(id);
    if (!session || session.expiresAt <= now) {
      this.sessions.delete(id);
      return undefined;
    }
    session.expiresAt = now + sessionLifetime(session.remember) * 1000;
    return session;
  }
}
