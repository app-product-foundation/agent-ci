const HOUR = 60 * 60 * 1000;

/** How long a session lives, in milliseconds. */
export function sessionLifetime(remember: boolean): number {
  return remember ? 30 * 24 * HOUR : 8 * HOUR;
}
