import { describe, expect, it } from "vitest";

import {
  eventWhen,
  fromLocalInput,
  priceLabel,
  spotAction,
  spotsLabel,
  toLocalInput,
  whatsappLink,
} from "./events";

describe("eventWhen", () => {
  it("gives the day and times for a one-day event, in gym time", () => {
    expect(eventWhen({ starts_at: "2026-12-26T04:00:00Z", ends_at: "2026-12-26T10:00:00Z" })).toBe(
      "Sat 26 Dec · 07:00 – 13:00",
    );
  });

  it("gives the first and last day when it runs longer", () => {
    expect(eventWhen({ starts_at: "2026-11-30T21:00:00Z", ends_at: "2026-12-31T20:59:00Z" })).toBe(
      "1 Dec – 31 Dec",
    );
  });
});

describe("labels", () => {
  it("prices", () => {
    expect(priceLabel(0)).toBe("Free");
    expect(priceLabel(1500)).toBe("KES 1,500");
  });

  it("spots", () => {
    expect(spotsLabel({ spots_left: null })).toBe("");
    expect(spotsLabel({ spots_left: undefined as unknown as null })).toBe("");
    expect(spotsLabel({ spots_left: 0 })).toBe("Full");
    expect(spotsLabel({ spots_left: 1 })).toBe("1 spot left");
    expect(spotsLabel({ spots_left: 12 })).toBe("12 spots left");
  });

  it("builds a WhatsApp link with the text filled in", () => {
    expect(whatsappLink("Hike & run\nSat")).toBe("https://wa.me/?text=Hike%20%26%20run%0ASat");
  });
});

describe("spotAction", () => {
  const open = {
    state: "published" as const,
    price_kes: 0,
    spots_left: 5,
    registration_open: true,
    my_registration: null,
    can_join: true,
  };
  const mine = (state: string) => ({
    my_registration: { id: "r", state, price_kes: 0, payment: null, created_at: "" } as never,
  });

  it.each([
    [{ ...open, state: "cancelled" as const, ...mine("going") }, "cancelled"],
    [{ ...open, ...mine("going"), registration_open: false }, "going"],
    [{ ...open, ...mine("awaiting_payment") }, "waiting"],
    [{ ...open, registration_open: false }, "closed"],
    [{ ...open, spots_left: 0 }, "full"],
    [{ ...open, can_join: false }, "renew"],
    [open, "join"],
    [{ ...open, ...mine("lapsed"), price_kes: 1500 }, "pay"],
  ])("%o -> %s", (event, expected) => {
    expect(spotAction(event)).toBe(expected);
  });
});

describe("datetime inputs", () => {
  it("round-trips through gym time", () => {
    expect(toLocalInput("2026-12-26T04:00:00Z")).toBe("2026-12-26T07:00");
    expect(toLocalInput(null)).toBe("");
    expect(fromLocalInput("2026-12-26T07:00")).toBe("2026-12-26T07:00:00+03:00");
  });
});
