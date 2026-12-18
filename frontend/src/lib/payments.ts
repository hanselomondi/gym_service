import type { DurationUnit } from "./subscriptions";

/** How a payment was made, in the words the front desk uses. */
export const METHOD_LABEL: Record<string, string> = {
  cash: "Cash",
  mpesa_prompt: "M-Pesa",
  mpesa_code: "M-Pesa code",
};

/** Payment states as people say them; "pending" means the phone hasn't answered yet. */
export const PAYMENT_STATE_LABEL: Record<string, string> = {
  pending: "Waiting",
  paid: "Paid",
  failed: "Failed",
  voided: "Voided",
};

/** How long to keep asking M-Pesa from the browser before suggesting to check back later. */
export const PROMPT_WAIT_MS = 150_000;
export const PROMPT_POLL_MS = 3_000;

/** M-Pesa codes are 10 letters and digits, e.g. SLK4H7XY2Q. Returns the cleaned code or null. */
export function cleanMpesaCode(raw: string): string | null {
  const code = raw.replace(/\s+/g, "").toUpperCase();
  return /^[A-Z0-9]{10}$/.test(code) ? code : null;
}

/** "+254712345678" -> "0712 345 678"; other numbers are shown as stored. */
export function localPhone(e164: string | null | undefined): string {
  if (!e164) return "";
  const m = /^\+254(\d{3})(\d{3})(\d{3})$/.exec(e164);
  return m ? `0${m[1]} ${m[2]} ${m[3]}` : e164;
}

/** "1 month", "3 months", "2 weeks", "10 days": how much `count` periods of a plan buy. */
export function periodsLabel(count: number, durationCount: number, unit: DurationUnit): string {
  const total = count * durationCount;
  return `${total} ${unit}${total === 1 ? "" : "s"}`;
}
