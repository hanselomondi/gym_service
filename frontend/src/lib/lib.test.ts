import { describe, expect, it } from "vitest";

import { stateLabel, toneForState } from "@/components/ui/status-pill";

import { problemCode, problemMessage } from "./problem";

describe("problem messages", () => {
  it("reads the stable code from the type URI", () => {
    expect(problemCode({ type: "https://docs.gymplatform.dev/errors/invalid-transition" })).toBe(
      "invalid-transition",
    );
  });

  it("uses friendly words for known codes and the API's words otherwise", () => {
    expect(problemMessage({ type: "…/errors/forbidden" }).title).toBe("You can't do that here");
    expect(problemMessage({ type: "…/errors/new-thing", title: "New thing" }).title).toBe(
      "New thing",
    );
    expect(problemMessage(null).title).toBe("Something went wrong");
  });
});

describe("status pill", () => {
  it("labels and colours states", () => {
    expect(stateLabel("pending_payment")).toBe("Pending payment");
    expect(toneForState("active")).toBe("good");
    expect(toneForState("invited")).toBe("info");
    expect(toneForState("something_new")).toBe("neutral");
  });
});
