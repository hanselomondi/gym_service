import { describe, expect, it } from "vitest";

import {
  checkOnboardForm,
  deliveryLine,
  fieldErrorsFrom,
  formatWhen,
  type OnboardValues,
  passwordProblem,
  splitName,
} from "./onboarding";

const valid: OnboardValues = {
  first_name: "Wanjiru",
  last_name: "Njoroge",
  phone_number: "0712 345 678",
  email: "",
  role: "client",
  channel: "sms",
};

describe("checkOnboardForm", () => {
  it("accepts a name, a phone number and SMS", () => {
    expect(checkOnboardForm(valid)).toEqual({});
  });

  it("needs both names", () => {
    expect(checkOnboardForm({ ...valid, first_name: " ", last_name: "" })).toEqual({
      first_name: "Enter their first name.",
      last_name: "Enter their last name.",
    });
  });

  it("needs a phone number or an email", () => {
    expect(checkOnboardForm({ ...valid, phone_number: "" })).toEqual({
      phone_number: "Add a phone number or an email.",
    });
  });

  it("needs a contact for the chosen channel", () => {
    expect(checkOnboardForm({ ...valid, channel: "email" }).channel).toMatch(/Add an email/);
    expect(
      checkOnboardForm({ ...valid, phone_number: "", email: "w@example.com", channel: "sms" })
        .channel,
    ).toMatch(/Add a phone number/);
  });
});

describe("fieldErrorsFrom", () => {
  it("keeps the first message per field", () => {
    expect(fieldErrorsFrom({ phone_number: ["Not a phone number.", "x"] })).toEqual({
      phone_number: "Not a phone number.",
    });
    expect(fieldErrorsFrom(undefined)).toEqual({});
    expect(fieldErrorsFrom({ email: [] })).toEqual({});
  });
});

describe("passwordProblem", () => {
  it.each([
    ["short", "short", "Use at least 10 characters."],
    ["254712345678", "254712345678", "Don't use your username as your password."],
    ["a-good-password", "a-good-passw0rd", "The two passwords don't match."],
  ])("refuses %s", (password, repeat, message) => {
    expect(passwordProblem(password, repeat, "254712345678")).toBe(message);
  });

  it("accepts a long, matching password", () => {
    expect(passwordProblem("a-good-password", "a-good-password", "254712345678")).toBeNull();
  });
});

describe("wording", () => {
  it("shows times in gym time", () => {
    expect(formatWhen("2026-12-17T11:05:00Z")).toBe("17 Dec, 14:05");
  });

  it("says where a link went", () => {
    expect(deliveryLine("sms", "+254712345678")).toBe("SMS to +254712345678");
    expect(deliveryLine("email", "w@example.com")).toBe("Email to w@example.com");
  });
});

describe("splitName", () => {
  it("keeps the first word as the first name", () => {
    expect(splitName("  Achieng   Atieno Otieno ")).toEqual({
      first_name: "Achieng",
      last_name: "Atieno Otieno",
    });
    expect(splitName("Kevin")).toEqual({ first_name: "Kevin", last_name: "" });
  });
});
