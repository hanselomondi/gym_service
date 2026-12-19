import { dayAfter, formatLongDay, gymToday } from "./subscriptions";

/** Every gym is in Kenya for now (see gymToday): East Africa Time, no daylight saving. */
const GYM_TIME_ZONE = "Africa/Nairobi";
const GYM_UTC_OFFSET = "+03:00";

export type PartOfDay = "morning" | "afternoon" | "evening";

export const PART_OF_DAY_LABEL: Record<PartOfDay, string> = {
  morning: "Morning",
  afternoon: "Afternoon",
  evening: "Evening",
};

/** The time an admin starts from when confirming a request for that part of the day. */
export const DEFAULT_TIME: Record<PartOfDay, string> = {
  morning: "08:00",
  afternoon: "14:00",
  evening: "18:00",
};

export const VISIT_STATE_LABEL: Record<string, string> = {
  new: "New",
  confirmed: "Confirmed",
  visited: "Visited",
  declined: "Declined",
  no_show: "No-show",
  expired: "Expired",
  joined: "Joined",
};

/** "Today · Sat 20 Dec", "Tomorrow · Sun 21 Dec", then "Mon 22 Dec". */
export function visitDayLabel(iso: string, today = gymToday()): string {
  if (iso === today) return `Today · ${formatLongDay(iso)}`;
  if (iso === dayAfter(today)) return `Tomorrow · ${formatLongDay(iso)}`;
  return formatLongDay(iso);
}

/** "Sat 20 Dec · evening": what the visitor asked for. */
export function askedFor(day: string, part: string): string {
  return `${formatLongDay(day)} · ${(PART_OF_DAY_LABEL[part as PartOfDay] ?? part).toLowerCase()}`;
}

/** A day and a "HH:MM" in gym time, as an ISO timestamp for the API. */
export function gymDateTime(day: string, time: string): string {
  return `${day}T${time}:00${GYM_UTC_OFFSET}`;
}

const whenFormat = new Intl.DateTimeFormat("en-GB", {
  weekday: "short",
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
  timeZone: GYM_TIME_ZONE,
});

/** "2026-12-20T15:30:00Z" -> "Sat 20 Dec, 18:30" (gym time). */
export function formatWhen(iso: string): string {
  const parts = Object.fromEntries(
    whenFormat.formatToParts(new Date(iso)).map((p) => [p.type, p.value]),
  );
  return `${parts.weekday} ${parts.day} ${parts.month}, ${parts.hour}:${parts.minute}`;
}

/** "just now", "5 minutes ago", "3 hours ago", "yesterday, 18:40", or "Thu 18 Dec". */
export function timeAgo(iso: string, now: Date = new Date()): string {
  const minutes = Math.floor((now.getTime() - new Date(iso).getTime()) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} minute${minutes === 1 ? "" : "s"} ago`;
  if (minutes < 24 * 60) {
    const hours = Math.floor(minutes / 60);
    return `${hours} hour${hours === 1 ? "" : "s"} ago`;
  }
  const when = formatWhen(iso);
  const day = gymToday(new Date(iso));
  if (dayAfter(day) === gymToday(now)) return `yesterday, ${when.split(", ")[1]}`;
  return when.split(", ")[0];
}

export type VisitLike = {
  state: string;
  preferred_day: string;
  visit_at?: string | null;
  created_at: string;
  updated_at: string;
};

/** The line under a request that says where it stands. */
export function visitStatusLine(visit: VisitLike, now: Date = new Date()): string {
  const at = visit.visit_at ? formatWhen(visit.visit_at) : "";
  switch (visit.state) {
    case "new": {
      const waitingLong = now.getTime() - new Date(visit.created_at).getTime() > 24 * 3_600_000;
      return `Requested ${timeAgo(visit.created_at, now)}${waitingLong ? " · waiting over a day" : ""}`;
    }
    case "confirmed":
      return `Confirmed for ${at}`;
    case "visited":
      return `Visited · booked for ${at}`;
    case "no_show":
      return `Did not come on ${at}`;
    case "declined":
      return `Declined ${timeAgo(visit.updated_at, now)}`;
    case "expired":
      return `No answer before ${formatLongDay(visit.preferred_day)}`;
    case "joined":
      return `Became a member ${timeAgo(visit.updated_at, now)}${at ? ` · visited ${at}` : ""}`;
    default:
      return "";
  }
}

/** "64% of visitors became members", or what to do when nobody has come yet. */
export function conversionNote(summary: {
  came_last_30_days: number;
  joined_after_visit_last_30_days: number;
}): string {
  const came = summary.came_last_30_days;
  if (!came) return "Nobody has come for a visit yet";
  const percent = Math.round((summary.joined_after_visit_last_30_days / came) * 100);
  return `${percent}% of visitors became members`;
}
