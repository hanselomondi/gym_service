import { formatDay, formatLongDay, gymToday } from "./subscriptions";

/** Every gym is in Kenya for now (see gymToday): East Africa Time, no daylight saving. */
const GYM_TIME_ZONE = "Africa/Nairobi";

/** What the helpers need from a class or shift. */
export type ScheduleLike = {
  kind: string;
  state: string;
  starts_at: string;
  ends_at: string;
  minutes: number;
};

export const KIND_LABEL: Record<string, string> = { class: "Class", shift: "Shift" };

/** "2026-12-20" plus `days` (may be negative). */
export function addDays(day: string, days: number): string {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

/** The Monday on or before `day`. Weeks run Monday to Sunday. */
export function weekStart(day: string): string {
  const weekday = new Date(`${day}T00:00:00Z`).getUTCDay(); // 0 = Sunday
  return addDays(day, -((weekday + 6) % 7));
}

/** The seven days from `start`. */
export function weekDays(start: string): string[] {
  return Array.from({ length: 7 }, (_, i) => addDays(start, i));
}

/** The week a `?week=` value points to, or this week when it's missing or malformed. */
export function weekFrom(value: unknown, today: string = gymToday()): string {
  const day = typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : today;
  return Number.isNaN(Date.parse(day)) ? weekStart(today) : weekStart(day);
}

/** "Week of 22 – 28 Dec", or "Week of 29 Dec – 4 Jan" across months. */
export function weekLabel(start: string): string {
  const end = addDays(start, 6);
  const [first, last] = [formatDay(start), formatDay(end)];
  const sameMonth = start.slice(0, 7) === end.slice(0, 7);
  return `Week of ${sameMonth ? first.split(" ")[0] : first} – ${last}`;
}

const timeFormat = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
  timeZone: GYM_TIME_ZONE,
});

/** "2026-12-20T03:00:00Z" -> "06:00" (gym time). */
export function gymTime(iso: string): string {
  return timeFormat.format(new Date(iso));
}

/** "2026-12-20T22:00:00Z" -> "2026-12-21" (the gym's day). */
export function gymDay(iso: string): string {
  return gymToday(new Date(iso), GYM_TIME_ZONE);
}

/** "05:00 – 13:00" */
export function timeRange(item: Pick<ScheduleLike, "starts_at" | "ends_at">): string {
  return `${gymTime(item.starts_at)} – ${gymTime(item.ends_at)}`;
}

/** 45 -> "45 min", 480 -> "8 h", 270 -> "4 h 30 min" */
export function lengthLabel(minutes: number): string {
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (!hours) return `${rest} min`;
  return rest ? `${hours} h ${rest} min` : `${hours} h`;
}

/** "Sat 29 Nov · 08:00 · 60 min" */
export function whenLabel(item: Pick<ScheduleLike, "starts_at" | "minutes">): string {
  return `${formatLongDay(gymDay(item.starts_at))} · ${gymTime(item.starts_at)} · ${item.minutes} min`;
}

/** Items grouped by gym day, in time order, for each of `days`. */
export function byDay<T extends Pick<ScheduleLike, "starts_at">>(
  items: T[],
  days: string[],
): Record<string, T[]> {
  const grouped: Record<string, T[]> = Object.fromEntries(days.map((day) => [day, []]));
  const sorted = [...items].sort((a, b) => a.starts_at.localeCompare(b.starts_at));
  for (const item of sorted) grouped[gymDay(item.starts_at)]?.push(item);
  return grouped;
}

/**
 * Hours someone is booked for: the scheduled (not cancelled) items, with overlaps counted
 * once, so a class inside your own shift adds nothing.
 */
export function scheduledHours(items: ScheduleLike[]): number {
  const spans = items
    .filter((i) => i.state === "scheduled")
    .map((i) => [Date.parse(i.starts_at), Date.parse(i.ends_at)] as const)
    .sort((a, b) => a[0] - b[0]);
  let total = 0;
  let [start, end] = [0, 0];
  for (const [from, to] of spans) {
    if (from > end) {
      total += end - start;
      [start, end] = [from, to];
    } else {
      end = Math.max(end, to);
    }
  }
  total += end - start;
  return Math.round((total / 3_600_000) * 10) / 10;
}

/** The next scheduled class that hasn't started yet. */
export function nextClass<T extends ScheduleLike>(
  items: T[],
  now: Date = new Date(),
): T | undefined {
  return items
    .filter((i) => i.kind === "class" && i.state === "scheduled" && Date.parse(i.starts_at) > +now)
    .sort((a, b) => a.starts_at.localeCompare(b.starts_at))[0];
}

/** "Today", "Tomorrow", or "Wed 24 Dec". */
export function relativeDay(day: string, today: string = gymToday()): string {
  if (day === today) return "Today";
  if (day === addDays(today, 1)) return "Tomorrow";
  return formatLongDay(day);
}
