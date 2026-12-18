/**
 * Wording and arithmetic for plans and subscriptions, shared by the admin screens, the
 * member home and the public site. Dates from the API are calendar dates ("2026-12-02")
 * in gym time; they are handled as UTC midnights so no timezone can shift them a day.
 */

export type DurationUnit = "day" | "week" | "month";
export type RenewalReason = "same" | "replaced" | "graduated";

export const CATEGORY_LABEL: Record<string, string> = {
  standard: "Standard",
  student: "Student",
  family: "Family",
  corporate: "Corporate",
  other: "Other",
};

const kes = new Intl.NumberFormat("en-KE", { maximumFractionDigits: 0 });

/** 3500 -> "3,500" (the "KES" label is set separately in the designs). */
export function formatKes(amount: number): string {
  return kes.format(amount);
}

/** (1, "month") -> "1 month"; (2, "week") -> "2 weeks". */
export function durationLabel(count: number, unit: DurationUnit): string {
  return `${count} ${unit}${count === 1 ? "" : "s"}`;
}

/** (1, "month") -> "per month"; (3, "month") -> "per 3 months"; (1, "day") -> "per day". */
export function perDuration(count: number, unit: DurationUnit): string {
  return count === 1 ? `per ${unit}` : `per ${durationLabel(count, unit)}`;
}

function parseDay(iso: string): Date {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d));
}

const dayFormat = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});
const longDayFormat = new Intl.DateTimeFormat("en-GB", {
  weekday: "short",
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});

/** "2026-12-02" -> "2 Dec" */
export function formatDay(iso: string): string {
  return dayFormat.format(parseDay(iso));
}

/** "2026-12-02" -> "Wed 2 Dec" */
export function formatLongDay(iso: string): string {
  return longDayFormat.format(parseDay(iso)).replace(",", "");
}

/** Today's date in gym time, as "YYYY-MM-DD". Every gym is in Kenya for now. */
export function gymToday(now: Date = new Date(), timeZone = "Africa/Nairobi"): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone }).format(now);
}

/** "2026-12-03" the day after an inclusive end date. */
export function dayAfter(iso: string): string {
  const next = parseDay(iso);
  next.setUTCDate(next.getUTCDate() + 1);
  return next.toISOString().slice(0, 10);
}

/** How far through a period today is, from 0 to 100, for the timeline bar. */
export function periodProgress(startsOn: string, endsOn: string, today: string): number {
  const start = parseDay(startsOn).getTime();
  const end = parseDay(endsOn).getTime() + 86_400_000; // inclusive end
  const now = parseDay(today).getTime() + 43_200_000; // the middle of today
  if (now <= start) return 0;
  if (now >= end) return 100;
  return Math.round(((now - start) / (end - start)) * 100);
}

/** The expiry warning shows in the last 7 days of an active subscription. */
export const EXPIRY_WARNING_DAYS = 7;

export function expiryWarning(state: string, daysLeft: number | null): boolean {
  return state === "active" && daysLeft !== null && daysLeft <= EXPIRY_WARNING_DAYS;
}

/** One sentence on what the next renewal will be, when it differs from the current plan. */
export function renewalNotice(
  reason: RenewalReason,
  plan: { name: string; price_kes: number },
): string | null {
  const price = `KES ${formatKes(plan.price_kes)}`;
  if (reason === "graduated")
    return `Your student proof will have ended by your next renewal, so you move to ${plan.name} (${price}). Bring a new student ID to the front desk to stay on the student rate.`;
  if (reason === "replaced")
    return `Your plan has been retired. From your next renewal you move to ${plan.name} (${price}).`;
  return null;
}

/** The same, for admins. */
export function renewalNoticeForAdmin(
  reason: RenewalReason,
  plan: { name: string; price_kes: number },
): string | null {
  const price = `KES ${formatKes(plan.price_kes)}`;
  if (reason === "graduated")
    return `Graduates to ${plan.name} (${price}) at renewal: no valid student proof by then.`;
  if (reason === "replaced")
    return `Moves to ${plan.name} (${price}) at renewal: their plan was retired.`;
  return null;
}
