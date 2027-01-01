import { sessionLifetime } from "../session/lifetime";
import type { Session } from "../session/store";

export function sessionCookie(session: Session): string {
  const attributes = ["Path=/", "HttpOnly", "Secure", "SameSite=Lax"];
  if (session.remember) {
    attributes.push(`Max-Age=${sessionLifetime(true)}`);
  }
  return [`sid=${session.id}`, ...attributes].join("; ");
}
