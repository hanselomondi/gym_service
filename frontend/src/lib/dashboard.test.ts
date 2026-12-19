import { describe, expect, it } from "vitest";

import {
  bucketLabels,
  changeSinceLastMonth,
  compactKes,
  isoWeek,
  niceMax,
  plural,
  revenueNote,
} from "./dashboard";
import { conversionNote } from "./visits";

describe("isoWeek", () => {
  it.each([
    ["2026-12-14", 51],
    ["2026-01-05", 2],
    ["2025-12-29", 1], // the week holding 1 Jan 2026's Thursday
    ["2020-12-28", 53],
  ])("%s is week %i", (iso, week) => {
    expect(isoWeek(iso)).toBe(week);
  });
});

describe("bucketLabels", () => {
  it("labels weeks, months and years", () => {
    expect(bucketLabels("week", "2026-12-14")).toEqual({ short: "W51", long: "Week of 14 Dec" });
    expect(bucketLabels("month", "2026-11-01")).toEqual({ short: "Nov", long: "November 2026" });
    expect(bucketLabels("year", "2026-01-01")).toEqual({ short: "2026", long: "2026" });
  });
});

describe("compactKes", () => {
  it.each([
    [950, "950"],
    [9_500, "9,500"],
    [684_500, "684.5K"],
    [700_000, "700K"],
    [1_250_000, "1.25M"],
  ])("%i → %s", (amount, text) => {
    expect(compactKes(amount)).toBe(text);
  });
});

describe("notes", () => {
  it("says how active memberships moved", () => {
    expect(changeSinceLastMonth(196, 185)).toBe("+11 since last month");
    expect(changeSinceLastMonth(180, 185)).toBe("5 fewer than last month");
    expect(changeSinceLastMonth(5, 5)).toBe("Same as last month");
  });

  it("gives the M-Pesa share", () => {
    expect(revenueNote(810, 190)).toBe("KES · 81% via M-Pesa");
    expect(revenueNote(0, 0)).toBe("KES · nothing paid yet");
  });

  it("gives the visit conversion", () => {
    expect(conversionNote({ came_last_30_days: 14, joined_after_visit_last_30_days: 9 })).toBe(
      "64% of visitors became members",
    );
    expect(conversionNote({ came_last_30_days: 0, joined_after_visit_last_30_days: 0 })).toBe(
      "Nobody has come for a visit yet",
    );
  });
});

describe("plural", () => {
  it("adds an s, or uses the given plural", () => {
    expect(plural(1, "membership")).toBe("1 membership");
    expect(plural(2, "membership")).toBe("2 memberships");
    expect(plural(0, "visitor")).toBe("0 visitors");
    expect(plural(3, "person", "people")).toBe("3 people");
  });
});

describe("niceMax", () => {
  it.each([
    [0, 1],
    [7, 10],
    [12, 20],
    [23, 25],
    [684_500, 1_000_000],
    [410_000, 500_000],
  ])("%i → %i", (max, top) => {
    expect(niceMax(max)).toBe(top);
  });
});
