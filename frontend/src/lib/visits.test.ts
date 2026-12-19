import { describe, expect, it } from "vitest";

import {
  askedFor,
  formatWhen,
  gymDateTime,
  timeAgo,
  visitDayLabel,
  visitStatusLine,
} from "./visits";

const now = new Date("2026-12-20T09:00:00Z"); // Sun 20 Dec, 12:00 in Nairobi

describe("visit dates", () => {
  it("labels the first days in words", () => {
    expect(visitDayLabel("2026-12-20", "2026-12-20")).toBe("Today · Sun 20 Dec");
    expect(visitDayLabel("2026-12-21", "2026-12-20")).toBe("Tomorrow · Mon 21 Dec");
    expect(visitDayLabel("2026-12-22", "2026-12-20")).toBe("Tue 22 Dec");
  });

  it("says what the visitor asked for", () => {
    expect(askedFor("2026-12-22", "evening")).toBe("Tue 22 Dec · evening");
    expect(askedFor("2026-12-22", "Lunchtime")).toBe("Tue 22 Dec · lunchtime");
  });

  it("turns a gym-time day and time into an instant and back", () => {
    const iso = gymDateTime("2026-12-22", "18:30");
    expect(iso).toBe("2026-12-22T18:30:00+03:00");
    expect(new Date(iso).toISOString()).toBe("2026-12-22T15:30:00.000Z");
    expect(formatWhen(iso)).toBe("Tue 22 Dec, 18:30");
  });

  it.each([
    ["2026-12-20T08:59:40Z", "just now"],
    ["2026-12-20T08:59:00Z", "1 minute ago"],
    ["2026-12-20T08:55:00Z", "5 minutes ago"],
    ["2026-12-20T08:00:00Z", "1 hour ago"],
    ["2026-12-20T07:00:00Z", "2 hours ago"],
    ["2026-12-19T05:40:00Z", "yesterday, 08:40"],
    ["2026-12-17T10:00:00Z", "Thu 17 Dec"],
  ])("%s was %s", (iso, expected) => {
    expect(timeAgo(iso, now)).toBe(expected);
  });
});

describe("visitStatusLine", () => {
  const base = {
    preferred_day: "2026-12-22",
    created_at: "2026-12-20T07:00:00Z",
    updated_at: "2026-12-20T07:00:00Z",
  };

  it("flags requests waiting over a day", () => {
    expect(visitStatusLine({ ...base, state: "new" }, now)).toBe("Requested 2 hours ago");
    expect(
      visitStatusLine({ ...base, state: "new", created_at: "2026-12-18T09:00:00Z" }, now),
    ).toBe("Requested Fri 18 Dec · waiting over a day");
  });

  it("shows the booked time", () => {
    const booked = { ...base, visit_at: "2026-12-22T15:30:00Z" };
    expect(visitStatusLine({ ...booked, state: "confirmed" }, now)).toBe(
      "Confirmed for Tue 22 Dec, 18:30",
    );
    expect(visitStatusLine({ ...booked, state: "no_show" }, now)).toBe(
      "Did not come on Tue 22 Dec, 18:30",
    );
    expect(visitStatusLine({ ...base, state: "expired" }, now)).toBe("No answer before Tue 22 Dec");
    expect(visitStatusLine({ ...booked, state: "visited" }, now)).toBe(
      "Visited · booked for Tue 22 Dec, 18:30",
    );
  });

  it("says when a request was declined, and nothing for unknown states", () => {
    expect(visitStatusLine({ ...base, state: "declined" }, now)).toBe("Declined 2 hours ago");
    expect(visitStatusLine({ ...base, state: "archived" }, now)).toBe("");
  });

  it("says when they became a member, and when they visited if they did", () => {
    const joined = { ...base, visit_at: "2026-12-22T15:30:00Z", state: "joined" };
    expect(visitStatusLine(joined, now)).toBe(
      "Became a member 2 hours ago · visited Tue 22 Dec, 18:30",
    );
    // Onboarded straight from the request, without a booked visit.
    expect(visitStatusLine({ ...base, state: "joined" }, now)).toBe("Became a member 2 hours ago");
  });
});
