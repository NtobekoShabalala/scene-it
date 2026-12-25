// Numbers and dates as the screens write them. Pure; tested in format.test.ts.

const pad = (n: number) => String(n).padStart(2, "0");

/** A moment in a film: 347.2 -> "5:47", 5025 -> "1:23:45". */
export function clockText(totalSeconds: number): string {
  const whole = Math.max(0, Math.floor(totalSeconds));
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  return hours ? `${hours}:${pad(minutes)}:${pad(whole % 60)}` : `${minutes}:${pad(whole % 60)}`;
}

export function secondsText(seconds: number): string {
  const whole = Math.max(1, Math.round(seconds));
  const [minutes, rest] = [Math.floor(whole / 60), whole % 60];
  return [minutes && countText(minutes, "minute"), rest && countText(rest, "second")].filter(Boolean).join(" ");
}

export function countText(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}

export function bytesText(bytes: number): string {
  const mb = bytes / (1024 * 1024);
  return mb >= 1 ? `${mb.toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

const DAY_MS = 86_400_000;
const startOfDay = (at: number) => new Date(at).setHours(0, 0, 0, 0);

/** Whole days between two moments, by the calendar: yesterday evening is 1, however few hours ago it was. */
export function daysAgo(at: number, now: number): number {
  return Math.round((startOfDay(now) - startOfDay(at)) / DAY_MS);
}

/** The heading a find sits under in the History. */
export function dayGroup(at: number, now: number): string {
  const days = daysAgo(at, now);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days < 7) return "This week";
  if (days < 14) return "Last week";
  return "Earlier";
}

export function timeText(at: number, locale?: string): string {
  return new Intl.DateTimeFormat(locale, { hour: "2-digit", minute: "2-digit" }).format(at);
}

export function dateText(at: number, locale?: string): string {
  return new Intl.DateTimeFormat(locale, { weekday: "short", day: "numeric", month: "short" }).format(at);
}

/** "Today, 00:41", "Yesterday, 21:30", then the date. */
export function whenText(at: number, now: number, locale?: string): string {
  const days = daysAgo(at, now);
  if (days <= 0) return `Today, ${timeText(at, locale)}`;
  if (days === 1) return `Yesterday, ${timeText(at, locale)}`;
  return dateText(at, locale);
}
