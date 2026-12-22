import { describe, expect, it } from "vitest";

import {
  allowanceLeftPercent,
  AUDIENCES,
  campaignLine,
  campaignSmsText,
  confirmBody,
  keyBytes,
  kindTopic,
  partsLabel,
  pushState,
  smsNote,
  smsParts,
} from "./notifications";

describe("smsParts", () => {
  it.each([
    ["", 0],
    ["a".repeat(160), 1],
    ["a".repeat(161), 2],
    ["a".repeat(306), 2],
    ["a".repeat(307), 3],
    ["€".repeat(80), 1],
    ["€".repeat(81), 2],
    ["a".repeat(70), 1],
    ["Karibu 🙂", 1],
    ["a".repeat(69) + "🙂", 2],
    ["\u2019".repeat(135), 3],
  ])("counts %j as %i", (text, parts) => {
    expect(smsParts(text)).toBe(parts);
  });
});

it("puts the gym's name before the SMS", () => {
  expect(campaignSmsText("Ironworks", "Closed Saturday.")).toBe("Ironworks: Closed Saturday.");
  expect(partsLabel(2)).toBe("2 SMS each");
});

it("names each kind of notification and offers every audience", () => {
  expect(kindTopic("expiry_soon")).toBe("Membership");
  expect(kindTopic("class_change")).toBe("Classes");
  expect(kindTopic("something_new")).toBe("Notice");
  expect(AUDIENCES.map((a) => a.value)).toContain("staff");
});

describe("smsNote", () => {
  const allowance = { month: "2026-12-01", allowance: 400, used: 100, left: 300 };

  it("says when SMS is off", () => {
    expect(smsNote({ by_sms: 5, sms_parts: 5, sms_fits: true, allowance }, false).tone).toBe(
      "quiet",
    );
  });

  it("says when nobody takes SMS", () => {
    expect(smsNote({ by_sms: 0, sms_parts: 0, sms_fits: true, allowance }, true)).toEqual({
      text: "Nobody in this audience gets gym news by SMS. It goes by inbox and push.",
      tone: "warn",
    });
  });

  it("warns when there aren't enough left", () => {
    expect(smsNote({ by_sms: 200, sms_parts: 400, sms_fits: false, allowance }, true).text).toBe(
      "This needs 400 SMS but only 300 are left this month. It goes by inbox and push only.",
    );
  });

  it("says what's left after sending", () => {
    expect(smsNote({ by_sms: 1, sms_parts: 2, sms_fits: true, allowance }, true).text).toBe(
      "Uses 2 SMS for 1 person. 298 left after sending.",
    );
    expect(smsNote({ by_sms: 3, sms_parts: 3, sms_fits: true, allowance }, true).text).toContain(
      "for 3 people",
    );
  });
});

it("gives the allowance left as a percentage", () => {
  expect(allowanceLeftPercent({ left: 100, allowance: 400 })).toBe(25);
  expect(allowanceLeftPercent({ left: 0, allowance: 0 })).toBe(0);
});

describe("campaignLine", () => {
  const base = { send_at: "2026-12-20T15:30:00Z", sent_at: null, recipients: 0, sms_sent: 0 };

  it("says when a scheduled or cancelled one goes or was due", () => {
    expect(campaignLine({ ...base, state: "scheduled" })).toBe("Goes Sun 20 Dec, 18:30");
    expect(campaignLine({ ...base, state: "cancelled" })).toBe("Was due Sun 20 Dec, 18:30");
  });

  it("says who a sent one reached", () => {
    expect(
      campaignLine({
        ...base,
        state: "sent",
        sent_at: "2026-12-20T15:31:00Z",
        recipients: 12,
        sms_sent: 4,
      }),
    ).toBe("Sent Sun 20 Dec, 18:31 to 12 people, 4 by SMS");
    expect(campaignLine({ ...base, state: "sent", recipients: 1 })).toBe(
      "Sent Sun 20 Dec, 18:30 to 1 person",
    );
  });
});

it("says what sending will do", () => {
  expect(confirmBody({ people: 1, sms: 0, later: null })).toBe(
    "It goes to 1 person by the inbox and push now. A sent message can't be taken back.",
  );
  expect(confirmBody({ people: 30, sms: 30, later: "Sun 20 Dec, 18:30" })).toBe(
    "It goes to 30 people by the inbox, push and 30 SMS on Sun 20 Dec, 18:30. You can cancel it until then.",
  );
});

it("decodes the push key", () => {
  expect(Array.from(keyBytes("AQID_-8"))).toEqual([1, 2, 3, 255, 239]);
});

describe("pushState", () => {
  const base = {
    supported: true,
    permission: "default" as const,
    subscribed: false,
    ios: false,
    standalone: false,
  };

  it("asks iPhone users to add the app to the home screen first", () => {
    expect(pushState({ ...base, ios: true })).toBe("install");
    expect(pushState({ ...base, ios: true, standalone: true })).toBe("off");
  });

  it("knows when push can't work or was blocked", () => {
    expect(pushState({ ...base, supported: false, permission: null })).toBe("unsupported");
    expect(pushState({ ...base, permission: "denied" })).toBe("blocked");
  });

  it("is on only when allowed and subscribed", () => {
    expect(pushState({ ...base, permission: "granted" })).toBe("off");
    expect(pushState({ ...base, permission: "granted", subscribed: true })).toBe("on");
  });
});
