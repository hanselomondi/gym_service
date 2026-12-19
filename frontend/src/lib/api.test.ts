import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { auth } = vi.hoisted(() => ({ auth: vi.fn() }));
vi.mock("server-only", () => ({}));
vi.mock("@/auth", () => ({ auth }));

import { api, publicApi } from "./api";

const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockResolvedValue(Response.json({ ok: true }));
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  fetchMock.mockReset();
  auth.mockReset();
});

function sent() {
  const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit & { headers: Headers }];
  return { url, init };
}

describe("api", () => {
  it("sends the user's token and the gym, without caching", async () => {
    auth.mockResolvedValue({ accessToken: "token-123" });
    const client = await api("ironworks");

    const { data } = await client.GET("/api/v1/me/");

    expect(data).toEqual({ ok: true });
    const { url, init } = sent();
    expect(url).toBe("http://localhost:8000/api/v1/me/");
    expect(init.method).toBe("GET");
    expect(init.body).toBeUndefined();
    expect(init.cache).toBe("no-store");
    expect(init.headers.get("Authorization")).toBe("Bearer token-123");
    expect(init.headers.get("X-Gym")).toBe("ironworks");
  });

  it("sends a POST body as plain text, and no token or gym when there are none", async () => {
    vi.stubEnv("API_URL", "http://api.test");
    auth.mockResolvedValue(null);
    const client = await api();

    await client.POST("/api/v1/memberships/{id}/transitions/{transition}/", {
      params: { path: { id: "m1", transition: "deactivate" } },
      body: { reason: "Moved away" },
    });

    const { url, init } = sent();
    expect(url).toBe("http://api.test/api/v1/memberships/m1/transitions/deactivate/");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ reason: "Moved away" });
    expect(init.headers.get("Authorization")).toBeNull();
    expect(init.headers.get("X-Gym")).toBeNull();
  });
});

describe("publicApi", () => {
  it("calls the public endpoints with no token", async () => {
    vi.stubEnv("API_URL", "http://api.test");

    await publicApi().GET("/api/v1/public/gyms/{slug}/", {
      params: { path: { slug: "ironworks" } },
    });

    const { url, init } = sent();
    expect(url).toBe("http://api.test/api/v1/public/gyms/ironworks/");
    expect(init.headers.get("Authorization")).toBeNull();
  });

  it("uses the local API by default", async () => {
    await publicApi().GET("/api/v1/public/gyms/{slug}/", {
      params: { path: { slug: "ironworks" } },
    });

    expect(sent().url).toBe("http://localhost:8000/api/v1/public/gyms/ironworks/");
  });
});
