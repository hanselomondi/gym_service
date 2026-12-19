/** Labels and figures for the admin dashboard. Dates are ISO days in gym time. */

import type { components } from "./api-types";
import { formatKes } from "./subscriptions";

export type Dashboard = components["schemas"]["Dashboard"];
export type Bucket = components["schemas"]["Bucket"];
export type SignupScale = "week" | "month" | "year";

function day(iso: string): Date {
  return new Date(`${iso}T00:00:00Z`);
}

const fmt = (options: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat("en-GB", { ...options, timeZone: "UTC" });

/** "Nov" */
export function monthShort(iso: string): string {
  return fmt({ month: "short" }).format(day(iso));
}

/** "November 2026" */
export function monthLong(iso: string): string {
  return fmt({ month: "long", year: "numeric" }).format(day(iso));
}

/** ISO 8601 week number of the week starting on `iso` (a Monday). */
export function isoWeek(iso: string): number {
  const thursday = day(iso);
  thursday.setUTCDate(thursday.getUTCDate() + 3 - ((thursday.getUTCDay() + 6) % 7));
  const yearStart = Date.UTC(thursday.getUTCFullYear(), 0, 1);
  return Math.floor((thursday.getTime() - yearStart) / 86_400_000 / 7) + 1;
}

/** Axis label and the longer label for its tooltip. */
export function bucketLabels(scale: SignupScale, iso: string): { short: string; long: string } {
  if (scale === "week") {
    return {
      short: `W${isoWeek(iso)}`,
      long: `Week of ${fmt({ day: "numeric", month: "short" }).format(day(iso))}`,
    };
  }
  if (scale === "month") return { short: monthShort(iso), long: monthLong(iso) };
  const year = iso.slice(0, 4);
  return { short: year, long: year };
}

/** 684500 → "684.5K", 1250000 → "1.25M", 950 → "950". */
export function compactKes(amount: number): string {
  if (amount >= 1_000_000) return `${trim(amount / 1_000_000, 2)}M`;
  if (amount >= 10_000) return `${trim(amount / 1_000, 1)}K`;
  return formatKes(amount);
}

function trim(value: number, digits: number): string {
  return String(Number(value.toFixed(digits)));
}

/** "+11 since last month", "3 fewer than last month", "Same as last month". */
export function changeSinceLastMonth(now: number, before: number): string {
  const diff = now - before;
  if (diff > 0) return `+${diff} since last month`;
  if (diff < 0) return `${-diff} fewer than last month`;
  return "Same as last month";
}

/** "KES · 81% via M-Pesa", or just "KES" before any money comes in. */
export function revenueNote(mpesa: number, cash: number): string {
  const total = mpesa + cash;
  if (!total) return "KES · nothing paid yet";
  return `KES · ${Math.round((mpesa / total) * 100)}% via M-Pesa`;
}

/** A tidy top for a bar chart's scale: 1, 2, 2.5 or 5 times a power of ten, at least `max`. */
export function niceMax(max: number): number {
  if (max <= 0) return 1;
  const power = 10 ** Math.floor(Math.log10(max));
  const step = [1, 2, 2.5, 5].find((s) => s * power >= max) ?? 10;
  return step * power;
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count} ${count === 1 ? one : many}`;
}
