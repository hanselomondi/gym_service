import { describe, expect, it } from "vitest";

import { cleanMpesaCode, localPhone, periodsLabel } from "./payments";

describe("payments helpers", () => {
  it("accepts M-Pesa codes typed loosely", () => {
    expect(cleanMpesaCode(" slk4h7 xy2q ")).toBe("SLK4H7XY2Q");
    expect(cleanMpesaCode("SLK4H7")).toBeNull();
    expect(cleanMpesaCode("SLK4H7XY2Q!")).toBeNull();
  });

  it("shows Kenyan numbers the local way", () => {
    expect(localPhone("+254712345678")).toBe("0712 345 678");
    expect(localPhone("+447700900123")).toBe("+447700900123");
    expect(localPhone(null)).toBe("");
  });

  it("says how long periods last in total", () => {
    expect(periodsLabel(1, 1, "month")).toBe("1 month");
    expect(periodsLabel(3, 1, "month")).toBe("3 months");
    expect(periodsLabel(2, 2, "week")).toBe("4 weeks");
  });
});
