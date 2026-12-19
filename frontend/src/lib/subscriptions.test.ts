import { describe, expect, it } from "vitest";

import {
  dayAfter,
  durationLabel,
  expiryWarning,
  formatDay,
  formatKes,
  formatLongDay,
  gymToday,
  perDuration,
  periodProgress,
  renewalNotice,
  renewalNoticeForAdmin,
} from "./subscriptions";

describe("money and durations", () => {
  it("formats shillings with separators", () => {
    expect(formatKes(3500)).toBe("3,500");
    expect(formatKes(500)).toBe("500");
  });

  it("names durations", () => {
    expect(durationLabel(1, "month")).toBe("1 month");
    expect(durationLabel(2, "week")).toBe("2 weeks");
    expect(perDuration(1, "day")).toBe("per day");
    expect(perDuration(3, "month")).toBe("per 3 months");
  });
});

describe("dates", () => {
  it("formats calendar dates without shifting them", () => {
    expect(formatDay("2026-12-02")).toBe("2 Dec");
    expect(formatLongDay("2026-12-02")).toBe("Wed 2 Dec");
    expect(dayAfter("2026-12-31")).toBe("2027-01-01");
  });

  it("uses gym time for today", () => {
    // 22:30 UTC on 17 Dec is already 18 Dec in Nairobi (UTC+3).
    expect(gymToday(new Date("2026-12-17T22:30:00Z"))).toBe("2026-12-18");
  });

  it("measures progress through a period", () => {
    expect(periodProgress("2026-12-01", "2026-12-10", "2026-11-30")).toBe(0);
    expect(periodProgress("2026-12-01", "2026-12-10", "2026-12-05")).toBe(45);
    expect(periodProgress("2026-12-01", "2026-12-10", "2026-12-11")).toBe(100);
  });
});

describe("notices", () => {
  it("warns in the last 7 days of an active subscription only", () => {
    expect(expiryWarning("active", 7)).toBe(true);
    expect(expiryWarning("active", 8)).toBe(false);
    expect(expiryWarning("pending_payment", null)).toBe(false);
    expect(expiryWarning("suspended", 2)).toBe(false);
  });

  it("explains a change of plan at renewal", () => {
    expect(renewalNotice("same", { name: "Standard", price_kes: 3500 })).toBeNull();
    expect(renewalNotice("graduated", { name: "Standard", price_kes: 3500 })).toMatch(
      /move to Standard \(KES 3,500\)/,
    );
    expect(renewalNotice("replaced", { name: "Standard 2027", price_kes: 3800 })).toMatch(
      /retired/,
    );
  });

  it("explains a change of plan at renewal to admins", () => {
    const plan = { name: "Standard", price_kes: 3500 };
    expect(renewalNoticeForAdmin("same", plan)).toBeNull();
    expect(renewalNoticeForAdmin("graduated", plan)).toBe(
      "Graduates to Standard (KES 3,500) at renewal: no valid student proof by then.",
    );
    expect(renewalNoticeForAdmin("replaced", plan)).toBe(
      "Moves to Standard (KES 3,500) at renewal: their plan was retired.",
    );
  });
});
