import type { components } from "./api-types";
import { formatWhen } from "./visits";

export type Audience = components["schemas"]["AudienceEnum"];
export type Campaign = components["schemas"]["Campaign"];
export type Reach = components["schemas"]["Reach"];
export type Allowance = components["schemas"]["Allowance"];
export type Notification = components["schemas"]["Notification"];

/** Who a message can go to, in the order the composer offers them. */
export const AUDIENCES: Array<{ value: Audience; label: string }> = [
  { value: "everyone", label: "Everyone" },
  { value: "active_members", label: "Active members" },
  { value: "expiring", label: "Plan ending soon" },
  { value: "expired_members", label: "Expired members" },
  { value: "plan_category", label: "On a type of plan" },
  { value: "event", label: "Going to an event" },
  { value: "staff", label: "Staff and instructors" },
];

/** What each kind of notification is about, shown above its title in the inbox. */
const KIND_TOPIC: Record<string, string> = {
  campaign: "From the gym",
  expiry_soon: "Membership",
  expiry_tomorrow: "Membership",
  expiry_today: "Membership",
  expired: "Membership",
  graduation: "Membership",
  class_change: "Classes",
  shift_change: "Your shifts",
  event_change: "Events",
  event_cancelled: "Events",
};

export function kindTopic(kind: string): string {
  return KIND_TOPIC[kind] ?? "Notice";
}

const GSM_BASIC = new Set(
  "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà",
);
const GSM_EXTENDED = new Set("^{}\\[~]|€\f");

/**
 * How many SMS a text takes: 160 plain characters in one, 153 a part when longer; with any
 * character outside the plain SMS alphabet (an emoji, a curly quote), 70 and 67.
 * The same count the API makes.
 */
export function smsParts(text: string): number {
  const chars = Array.from(text);
  if (chars.length === 0) return 0;
  const plain = chars.every((c) => GSM_BASIC.has(c) || GSM_EXTENDED.has(c));
  if (plain) {
    const length = chars.reduce((n, c) => n + (GSM_EXTENDED.has(c) ? 2 : 1), 0);
    return length <= 160 ? 1 : Math.ceil(length / 153);
  }
  return text.length <= 70 ? 1 : Math.ceil(text.length / 67); // UTF-16 units, as SMS counts them
}

/** The SMS a campaign sends: the gym's name first, so people know who it's from. */
export function campaignSmsText(gymName: string, body: string): string {
  return `${gymName}: ${body}`;
}

/** "1 SMS each", "3 SMS each". */
export function partsLabel(parts: number): string {
  return `${parts} SMS each`;
}

export type Note = { text: string; tone: "quiet" | "warn" };

/** What the SMS meter says under the composer, before sending. */
export function smsNote(
  reach: Pick<Reach, "by_sms" | "sms_parts" | "sms_fits" | "allowance">,
  smsOn: boolean,
): Note {
  if (!smsOn) {
    return {
      text: "SMS is off for this message. Membership reminders and receipts never count against the allowance.",
      tone: "quiet",
    };
  }
  if (reach.by_sms === 0) {
    return {
      text: "Nobody in this audience gets gym news by SMS. It goes by inbox and push.",
      tone: "warn",
    };
  }
  if (!reach.sms_fits) {
    return {
      text: `This needs ${reach.sms_parts} SMS but only ${reach.allowance.left} are left this month. It goes by inbox and push only.`,
      tone: "warn",
    };
  }
  const after = reach.allowance.left - reach.sms_parts;
  return {
    text: `Uses ${reach.sms_parts} SMS for ${reach.by_sms} ${reach.by_sms === 1 ? "person" : "people"}. ${after} left after sending.`,
    tone: "quiet",
  };
}

/** The percentage of this month's campaign SMS still left, for the meter. */
export function allowanceLeftPercent(allowance: Pick<Allowance, "left" | "allowance">): number {
  if (allowance.allowance <= 0) return 0;
  return Math.round((allowance.left / allowance.allowance) * 100);
}

/** The line under a campaign in the list: when it goes or went, and how far it reached. */
export function campaignLine(
  campaign: Pick<Campaign, "state" | "send_at" | "sent_at" | "recipients" | "sms_sent">,
): string {
  if (campaign.state === "scheduled") return `Goes ${formatWhen(campaign.send_at)}`;
  if (campaign.state === "cancelled") return `Was due ${formatWhen(campaign.send_at)}`;
  const people = `${campaign.recipients} ${campaign.recipients === 1 ? "person" : "people"}`;
  const sms = campaign.sms_sent ? `, ${campaign.sms_sent} by SMS` : "";
  return `Sent ${formatWhen(campaign.sent_at ?? campaign.send_at)} to ${people}${sms}`;
}

/** The words for the confirm step before a campaign goes out or is scheduled. */
export function confirmBody({
  people,
  sms,
  later,
}: {
  people: number;
  sms: number;
  later: string | null;
}): string {
  const who = `${people} ${people === 1 ? "person" : "people"}`;
  const how = sms > 0 ? `the inbox, push and ${sms} SMS` : "the inbox and push";
  if (later) return `It goes to ${who} by ${how} on ${later}. You can cancel it until then.`;
  return `It goes to ${who} by ${how} now. A sent message can't be taken back.`;
}

/** The VAPID public key, as the bytes the browser's PushManager wants. */
export function keyBytes(base64url: string): Uint8Array<ArrayBuffer> {
  const padded = `${base64url}${"=".repeat((4 - (base64url.length % 4)) % 4)}`
    .replace(/-/g, "+")
    .replace(/_/g, "/");
  const raw = atob(padded);
  const bytes = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return bytes;
}

export type PushState = "unsupported" | "install" | "blocked" | "off" | "on";

/**
 * Whether this browser can get push, and whether it does. iPhones only allow it once the
 * site is added to the home screen.
 */
export function pushState({
  supported,
  permission,
  subscribed,
  ios,
  standalone,
}: {
  supported: boolean;
  permission: NotificationPermission | null;
  subscribed: boolean;
  ios: boolean;
  standalone: boolean;
}): PushState {
  if (ios && !standalone) return "install";
  if (!supported) return "unsupported";
  if (permission === "denied") return "blocked";
  return permission === "granted" && subscribed ? "on" : "off";
}
