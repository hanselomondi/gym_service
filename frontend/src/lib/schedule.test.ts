import { describe, expect, it } from "vitest";

import {
  addDays,
  byDay,
  gymDay,
  gymTime,
  lengthLabel,
  nextClass,
  relativeDay,
  scheduledHours,
  timeRange,
  weekDays,
  weekFrom,
  weekLabel,
  weekStart,
  whenLabel,
} from "./schedule";

/** An item at a Nairobi time: "2026-12-22 06:00" for `minutes`. */
function item(local: string, minutes = 60, extra: { kind?: string; state?: string } = {}) {
  const start = new Date(`${local.replace(" ", "T")}:00+03:00`);
  return {
    kind: extra.kind ?? "class",
    state: extra.state ?? "scheduled",
    starts_at: start.toISOString(),
    ends_at: new Date(+start + minutes * 60_000).toISOString(),
    minutes,
  };
}

describe("weeks", () => {
  it("start on Monday", () => {
    expect(weekStart("2026-12-20")).toBe("2026-12-14"); // Sunday
    expect(weekStart("2026-12-21")).toBe("2026-12-21"); // Monday
    expect(weekStart("2026-12-23")).toBe("2026-12-21");
  });

  it("list seven days", () => {
    expect(weekDays("2026-12-28")).toEqual([
      "2026-12-28",
      "2026-12-29",
      "2026-12-30",
      "2026-12-31",
      "2027-01-01",
      "2027-01-02",
      "2027-01-03",
    ]);
    expect(addDays("2026-03-01", -1)).toBe("2026-02-28");
  });

  it("come from ?week=, or this week", () => {
    expect(weekFrom("2026-12-24", "2026-12-20")).toBe("2026-12-21");
    expect(weekFrom(undefined, "2026-12-20")).toBe("2026-12-14");
    expect(weekFrom("next", "2026-12-20")).toBe("2026-12-14");
    expect(weekFrom("2026-13-45", "2026-12-20")).toBe("2026-12-14");
    expect(weekFrom(["2026-12-24"], "2026-12-20")).toBe("2026-12-14");
  });

  it("are labelled by their days", () => {
    expect(weekLabel("2026-11-24")).toBe("Week of 24 – 30 Nov");
    expect(weekLabel("2026-12-28")).toBe("Week of 28 Dec – 3 Jan");
  });
});

describe("times", () => {
  it("are shown in gym time", () => {
    expect(gymTime("2026-12-22T03:00:00Z")).toBe("06:00");
    expect(gymDay("2026-12-22T22:30:00Z")).toBe("2026-12-23");
    expect(timeRange(item("2026-12-22 05:00", 480))).toBe("05:00 – 13:00");
    expect(whenLabel(item("2026-11-29 08:00"))).toBe("Sun 29 Nov · 08:00 · 60 min");
  });

  it.each([
    [45, "45 min"],
    [60, "1 h"],
    [480, "8 h"],
    [270, "4 h 30 min"],
  ])("%i minutes is %s", (minutes, label) => {
    expect(lengthLabel(minutes)).toBe(label);
  });

  it("name the next days in words", () => {
    expect(relativeDay("2026-12-20", "2026-12-20")).toBe("Today");
    expect(relativeDay("2026-12-21", "2026-12-20")).toBe("Tomorrow");
    expect(relativeDay("2026-12-23", "2026-12-20")).toBe("Wed 23 Dec");
  });
});

describe("byDay", () => {
  it("groups by gym day in time order and drops days outside the week", () => {
    const late = item("2026-12-22 18:30");
    const early = item("2026-12-22 06:00");
    const nextWeek = item("2026-12-29 06:00");
    const grouped = byDay([late, nextWeek, early], ["2026-12-22", "2026-12-23"]);
    expect(grouped["2026-12-22"]).toEqual([early, late]);
    expect(grouped["2026-12-23"]).toEqual([]);
  });
});

describe("scheduledHours", () => {
  it("counts overlapping time once and skips cancelled items", () => {
    const items = [
      item("2026-12-22 05:30", 240, { kind: "shift" }),
      item("2026-12-22 06:00", 60), // inside the shift
      item("2026-12-22 09:00", 60), // half outside it
      item("2026-12-23 18:30", 45),
      item("2026-12-24 06:00", 60, { state: "cancelled" }),
    ];
    expect(scheduledHours(items)).toBe(5.3); // 4 h shift + 30 min + 45 min
    expect(scheduledHours([])).toBe(0);
  });
});

describe("nextClass", () => {
  const now = new Date("2026-12-22T04:00:00Z"); // 07:00 Nairobi
  it("is the next scheduled class still to come", () => {
    const started = item("2026-12-22 06:30");
    const shift = item("2026-12-22 08:00", 60, { kind: "shift" });
    const cancelled = item("2026-12-22 09:00", 60, { state: "cancelled" });
    const later = item("2026-12-23 18:30");
    const soon = item("2026-12-22 18:30");
    expect(nextClass([started, shift, cancelled, later, soon], now)).toBe(soon);
    expect(nextClass([started], now)).toBeUndefined();
  });
});
