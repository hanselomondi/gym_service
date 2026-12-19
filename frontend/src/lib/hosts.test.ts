import { afterEach, beforeEach, describe, expect, it } from "vitest";

import {
  gymSlugFromHost,
  gymUrl,
  requestOrigin,
  safeUrl,
  sessionCookieDomain,
  signInUrl,
} from "./hosts";

const saved = process.env.AUTH_URL;
beforeEach(() => {
  process.env.AUTH_URL = "http://app.localhost";
});
afterEach(() => {
  process.env.AUTH_URL = saved;
});

describe("gym hosts", () => {
  it.each([
    ["ironworks.app.localhost", "ironworks"],
    ["IronWorks.App.Localhost", "ironworks"],
    ["app.localhost", null],
    ["api.app.localhost", null],
    ["www.app.localhost", null],
    ["a.b.app.localhost", null],
    ["ironworks.app.localhost.evil.example", null],
    ["ironworks.localhost", null],
    ["-bad.app.localhost", null],
    [null, null],
  ])("%s belongs to gym %s", (host, slug) => {
    expect(gymSlugFromHost(host)).toBe(slug);
  });

  it("keeps the platform's scheme and port", () => {
    process.env.AUTH_URL = "http://app.localhost:3000";
    expect(gymUrl("ironworks", "/admin?x=1")).toBe("http://ironworks.app.localhost:3000/admin?x=1");
    expect(gymSlugFromHost("ironworks.app.localhost:3000")).toBe("ironworks");
    expect(gymSlugFromHost("ironworks.app.localhost")).toBeNull();
  });

  it("signs in on the platform and comes back to the gym", () => {
    expect(signInUrl("ironworks", "/me")).toBe(
      "http://app.localhost/login?callbackUrl=http%3A%2F%2Fironworks.app.localhost%2Fme",
    );
  });

  it("knows a request's public origin from its host", () => {
    const at = (host: string) => requestOrigin(new Headers({ host }));
    expect(at("ironworks.app.localhost")).toBe("http://ironworks.app.localhost");
    expect(at("web:3000")).toBe("http://app.localhost");
    expect(
      requestOrigin(
        new Headers({ host: "web:3000", "x-forwarded-host": "kilimani.app.localhost" }),
      ),
    ).toBe("http://kilimani.app.localhost");
  });

  it("shares the session cookie with subdomains, except on bare localhost", () => {
    expect(sessionCookieDomain()).toBe("app.localhost");
    process.env.AUTH_URL = "https://dev.gymplatform.co.ke";
    expect(sessionCookieDomain()).toBe("dev.gymplatform.co.ke");
    process.env.AUTH_URL = "http://localhost:3000";
    expect(sessionCookieDomain()).toBeUndefined();
  });
});

describe("safeUrl", () => {
  const gym = "http://ironworks.app.localhost";

  it.each([
    ["/admin?role=client", "http://ironworks.app.localhost/admin?role=client"],
    ["http://app.localhost/", "http://app.localhost/"],
    ["http://kilimani.app.localhost/me", "http://kilimani.app.localhost/me"],
  ])("keeps our own target %s", (input, expected) => {
    expect(safeUrl(input, gym)).toBe(expected);
  });

  it.each([
    "https://evil.example/",
    "//evil.example/x",
    "/\\evil.example",
    "https://ironworks.app.localhost/", // wrong scheme
    "http://api.app.localhost/",
    "http://app.localhost.evil.example/",
    "javascript:alert(1)",
    "http://[bad", // not a URL at all
    "",
    null,
    undefined,
  ])("rejects %s", (input) => {
    expect(safeUrl(input, gym)).toBe("http://ironworks.app.localhost/");
  });
});
