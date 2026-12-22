import { describe, expect, it } from "vitest";

import {
  AREA_LABEL,
  EQUIPMENT_STATE_LABEL,
  equipmentNote,
  movementLabel,
  PAID_WITH,
  stockBar,
  wholeNumber,
} from "./inventory";

it("names areas, states and ways to pay", () => {
  expect(AREA_LABEL.free_weights).toBe("Free weights");
  expect(EQUIPMENT_STATE_LABEL.under_maintenance).toBe("Under maintenance");
  expect(PAID_WITH[0]).toEqual({ value: "mpesa", label: "M-Pesa" });
});

describe("equipmentNote", () => {
  const repair = {
    id: "r1",
    problem: "Belt slipping",
    opened_by_name: "Grace",
    created_at: "2026-11-21T08:00:00Z",
    closed_at: null,
    cost_kes: null,
  };

  it("says what's wrong, when and who said so", () => {
    expect(equipmentNote({ notes: "Serviced Oct", open_repair: repair })).toBe(
      "Belt slipping · reported 21 Nov by Grace",
    );
    expect(equipmentNote({ open_repair: { ...repair, opened_by_name: "" } })).toBe(
      "Belt slipping · reported 21 Nov",
    );
  });

  it("shows the notes otherwise", () => {
    expect(equipmentNote({ notes: "Serviced Oct", open_repair: null })).toBe("Serviced Oct");
    expect(equipmentNote({ open_repair: null })).toBe("");
  });
});

describe("stockBar", () => {
  it("leaves room past the reorder level", () => {
    expect(stockBar({ on_hand: 14, reorder_level: 30 })).toEqual({ fill: 23, mark: 50 });
  });

  it("fills when there's more than twice the reorder level", () => {
    expect(stockBar({ on_hand: 40, reorder_level: 10 })).toEqual({ fill: 100, mark: 25 });
  });

  it("copes with nothing on hand and no level", () => {
    expect(stockBar({ on_hand: 0, reorder_level: 0 })).toEqual({ fill: 0, mark: 0 });
    expect(stockBar({ on_hand: 3 })).toEqual({ fill: 100, mark: 0 });
  });
});

describe("movementLabel", () => {
  it("says what changed", () => {
    expect(movementLabel({ kind: "received", change: 20, on_hand_after: 30, cost_kes: null })).toBe(
      "Received 20",
    );
    expect(movementLabel({ kind: "received", change: 12, on_hand_after: 12, cost_kes: 3600 })).toBe(
      "Received 12 for KES 3,600",
    );
    expect(movementLabel({ kind: "used", change: -3, on_hand_after: 7, cost_kes: null })).toBe(
      "Used 3",
    );
    expect(movementLabel({ kind: "counted", change: -3, on_hand_after: 7, cost_kes: null })).toBe(
      "Counted: 7 (was 10)",
    );
    expect(movementLabel({ kind: "counted", change: 0, on_hand_after: 7, cost_kes: null })).toBe(
      "Counted: 7",
    );
  });
});

it("reads whole numbers from form fields", () => {
  expect(wholeNumber("4,500")).toBe(4500);
  expect(wholeNumber("")).toBeNull();
  expect(wholeNumber("0")).toBe(0);
});
