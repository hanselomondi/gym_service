import { describe, expect, it, vi } from "vitest";

const { headers } = vi.hoisted(() => ({ headers: vi.fn() }));
vi.mock("server-only", () => ({}));
vi.mock("next/headers", () => ({ headers }));

import { visitorHeaders } from "./visitor";

describe("visitorHeaders", () => {
  it.each([
    [{ "x-forwarded-for": "203.0.113.7, 10.0.0.1" }, { "X-Visitor-IP": "203.0.113.7" }],
    [{ "x-real-ip": "198.51.100.2" }, { "X-Visitor-IP": "198.51.100.2" }],
    [{}, {}],
  ])("forwards the visitor's address from %o", async (incoming, expected) => {
    headers.mockResolvedValue(new Headers(incoming));
    expect(await visitorHeaders()).toEqual(expected);
  });
});
