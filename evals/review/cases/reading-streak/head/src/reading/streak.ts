import type { ReadingSession } from "./session";

const DAY = 24 * 60 * 60 * 1000;

const dayOf = (date: Date) => date.toISOString().slice(0, 10);

/** Days in a row with a session, counted back from today, or from yesterday when today has none yet. */
export function readingStreak(sessions: ReadingSession[], now: Date): number {
  const days = new Set(sessions.map((session) => dayOf(session.startedAt)));
  let day = days.has(dayOf(now)) ? now : new Date(now.getTime() - DAY);
  let streak = 0;
  while (days.has(dayOf(day))) {
    streak += 1;
    day = new Date(day.getTime() - DAY);
  }
  return streak;
}
