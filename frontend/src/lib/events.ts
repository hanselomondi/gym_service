import type { Event as GymEvent } from "./api";
import { gymDay, gymTime } from "./schedule";
import { gymDateTime } from "./visits";
import { formatDay, formatKes, formatLongDay } from "./subscriptions";

/** "Sat 27 Dec · 07:00 – 13:00", or "1 Dec – 31 Dec" when it runs over several days. */
export function eventWhen(event: Pick<GymEvent, "starts_at" | "ends_at">): string {
  const [first, last] = [gymDay(event.starts_at), gymDay(event.ends_at)];
  if (first === last) {
    return `${formatLongDay(first)} · ${gymTime(event.starts_at)} – ${gymTime(event.ends_at)}`;
  }
  return `${formatDay(first)} – ${formatDay(last)}`;
}

/** "Free" or "KES 1,500". */
export function priceLabel(priceKes: number): string {
  return priceKes === 0 ? "Free" : `KES ${formatKes(priceKes)}`;
}

/** "12 spots left", "1 spot left", "Full", or "" when there's no limit. */
export function spotsLabel(event: Pick<GymEvent, "spots_left">): string {
  const left = event.spots_left;
  if (left === null || left === undefined) return "";
  if (left === 0) return "Full";
  return `${left} ${left === 1 ? "spot" : "spots"} left`;
}

/** A WhatsApp link that opens a chat picker with `text` filled in, ready for the gym's group. */
export function whatsappLink(text: string): string {
  return `https://wa.me/?text=${encodeURIComponent(text)}`;
}

/**
 * What the member's button should offer for an event.
 * - `join`: free, open, room for them. `pay`: the same, but it costs money.
 * - `waiting`: an M-Pesa prompt is on their phone. `going`: the spot is theirs.
 * - `full`, `closed`, `cancelled`: nothing to do. `renew`: their membership isn't active.
 */
export type SpotAction =
  "join" | "pay" | "waiting" | "going" | "full" | "closed" | "cancelled" | "renew";

export function spotAction(
  event: Pick<
    GymEvent,
    "state" | "price_kes" | "spots_left" | "registration_open" | "my_registration" | "can_join"
  >,
): SpotAction {
  const mine = event.my_registration?.state;
  if (event.state === "cancelled") return "cancelled";
  if (mine === "going") return "going";
  if (mine === "awaiting_payment") return "waiting";
  if (!event.registration_open) return "closed";
  if (event.spots_left === 0) return "full";
  if (!event.can_join) return "renew";
  return event.price_kes === 0 ? "join" : "pay";
}

/** Event and spot states, in the words members and staff use. */
export const EVENT_STATE_LABEL: Record<string, string> = {
  draft: "Draft",
  published: "Published",
  cancelled: "Cancelled",
  going: "Going",
  awaiting_payment: "Waiting for payment",
  lapsed: "Payment didn't go through",
  refund_due: "Refund to send",
  refunded: "Refunded",
};

/** "2026-12-27T04:00:00Z" -> "2026-12-27T07:00", for a datetime-local input (gym time). */
export function toLocalInput(iso: string | null | undefined): string {
  return iso ? `${gymDay(iso)}T${gymTime(iso)}` : "";
}

/** "2026-12-27T07:00" from a datetime-local input -> an ISO time in the gym's zone. */
export function fromLocalInput(local: string): string {
  const [day, time] = local.split("T");
  return gymDateTime(day, time);
}
