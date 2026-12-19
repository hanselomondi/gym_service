import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  auth: vi.fn(),
  get: vi.fn(),
  redirect: vi.fn((url: string) => {
    throw new Error(`redirect ${url}`);
  }),
  notFound: vi.fn(() => {
    throw new Error("not found");
  }),
  forbidden: vi.fn(() => {
    throw new Error("forbidden");
  }),
}));
vi.mock("server-only", () => ({}));
vi.mock("@/auth", () => ({ auth: mocks.auth }));
vi.mock("./api", () => ({ api: async () => ({ GET: mocks.get }) }));
vi.mock("next/navigation", () => ({
  redirect: mocks.redirect,
  notFound: mocks.notFound,
  forbidden: mocks.forbidden,
}));

import { areaFor, displayName, getMe, requireGymRole } from "./session";

const gym = (slug: string, role: string, state = "active") => ({
  gym_slug: slug,
  gym_name: slug,
  role,
  state,
});

function signedInAs(me: object) {
  mocks.auth.mockResolvedValue({ user: { name: "x" } });
  mocks.get.mockResolvedValue({ data: { is_platform_admin: false, gyms: [], ...me } });
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe("areaFor", () => {
  it.each([
    ["admin", "/admin"],
    ["instructor", "/staff"],
    ["staff", "/staff"],
    ["client", "/me"],
  ])("sends %s to %s", (role, path) => {
    expect(areaFor(role)).toBe(path);
  });
});

describe("getMe", () => {
  it("is null when signed out or the session failed", async () => {
    mocks.auth.mockResolvedValue(null);
    expect(await getMe()).toBeNull();
    mocks.auth.mockResolvedValue({ user: { name: "x" }, error: "RefreshTokenError" });
    expect(await getMe()).toBeNull();
    expect(mocks.get).not.toHaveBeenCalled();
  });

  it("returns /me/, or null when the API gives nothing", async () => {
    signedInAs({ username: "achieng" });
    expect(await getMe()).toMatchObject({ username: "achieng" });
    expect(mocks.get).toHaveBeenCalledWith("/api/v1/me/");

    mocks.get.mockResolvedValue({ error: { status: 500 } });
    expect(await getMe()).toBeNull();
  });
});

describe("requireGymRole", () => {
  it("sends signed-out visitors to sign in", async () => {
    mocks.auth.mockResolvedValue(null);
    await expect(requireGymRole("ironworks", ["admin"])).rejects.toThrow("redirect");
    expect(mocks.redirect).toHaveBeenCalledWith(expect.stringContaining("/login"));
  });

  it("lets in a member with an allowed role", async () => {
    signedInAs({ gyms: [gym("ironworks", "admin")] });
    await expect(requireGymRole("ironworks", ["admin"])).resolves.toMatchObject({ role: "admin" });
  });

  it("hides gyms the person isn't active in", async () => {
    signedInAs({ gyms: [gym("ironworks", "admin", "deactivated"), gym("kilimani", "admin")] });
    await expect(requireGymRole("ironworks", ["admin"])).rejects.toThrow("not found");
  });

  it("forbids a role that isn't allowed here", async () => {
    signedInAs({ gyms: [gym("ironworks", "client")] });
    await expect(requireGymRole("ironworks", ["admin"])).rejects.toThrow("forbidden");
  });

  it("lets platform admins in, as admin where they have no role", async () => {
    signedInAs({ is_platform_admin: true, gyms: [gym("kilimani", "client")] });
    await expect(requireGymRole("ironworks", ["admin"])).resolves.toMatchObject({ role: "admin" });
    await expect(requireGymRole("kilimani", ["admin"])).resolves.toMatchObject({ role: "client" });
  });
});

describe("displayName", () => {
  it("joins the names, falling back to the username", () => {
    expect(displayName({ first_name: "Achieng", last_name: "Otieno", username: "a" })).toBe(
      "Achieng Otieno",
    );
    expect(displayName({ first_name: "", last_name: "", username: "ironworks-admin" })).toBe(
      "ironworks-admin",
    );
  });
});
