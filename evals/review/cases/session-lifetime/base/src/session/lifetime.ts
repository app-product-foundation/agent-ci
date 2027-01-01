const HOUR = 60 * 60;

export function sessionLifetime(remember: boolean): number {
  return remember ? 30 * 24 * HOUR : 8 * HOUR;
}
