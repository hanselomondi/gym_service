import type { components } from "./api-types";
import { formatDay, formatKes } from "./subscriptions";

export type Equipment = components["schemas"]["Equipment"];
export type StockItem = components["schemas"]["StockItem"];
export type StockMovement = components["schemas"]["StockMovement"];
export type EquipmentSummary = components["schemas"]["EquipmentSummary"];
export type ExpenseMethod = components["schemas"]["ExpenseMethodEnum"];
export type EquipmentArea = components["schemas"]["EquipmentAreaEnum"];

export const AREA_LABEL: Record<EquipmentArea, string> = {
  cardio: "Cardio",
  strength: "Strength",
  free_weights: "Free weights",
  studio: "Studio",
  other: "Other",
};

export const EQUIPMENT_STATE_LABEL: Record<string, string> = {
  in_service: "In service",
  under_maintenance: "Under maintenance",
  retired: "Retired",
};

/** How an expense was paid, in the order forms offer them. */
export const PAID_WITH: Array<{ value: ExpenseMethod; label: string }> = [
  { value: "mpesa", label: "M-Pesa" },
  { value: "cash", label: "Cash" },
  { value: "bank", label: "Bank transfer" },
  { value: "card", label: "Card" },
  { value: "other", label: "Other" },
];

/** The line under an equipment's name: what's wrong with it, or its notes. */
export function equipmentNote(equipment: Pick<Equipment, "notes" | "open_repair">): string {
  const repair = equipment.open_repair;
  if (!repair) return equipment.notes ?? "";
  const who = repair.opened_by_name ? ` by ${repair.opened_by_name}` : "";
  return `${repair.problem} · reported ${formatDay(repair.created_at.slice(0, 10))}${who}`;
}

/**
 * Where the on-hand bar ends and where the reorder mark sits, as percentages of a scale
 * that leaves room past the reorder level, so a well-stocked item doesn't fill the bar.
 */
export function stockBar(item: Pick<StockItem, "on_hand" | "reorder_level">): {
  fill: number;
  mark: number;
} {
  const scale = Math.max(item.on_hand, (item.reorder_level ?? 0) * 2, 1);
  return {
    fill: Math.round((item.on_hand / scale) * 100),
    mark: Math.round(((item.reorder_level ?? 0) / scale) * 100),
  };
}

/** "Received 20", "Used 3", "Counted: 7 (was 10)". */
export function movementLabel(
  movement: Pick<StockMovement, "kind" | "change" | "on_hand_after" | "cost_kes">,
): string {
  const cost = movement.cost_kes ? ` for KES ${formatKes(movement.cost_kes)}` : "";
  if (movement.kind === "received") return `Received ${movement.change}${cost}`;
  if (movement.kind === "used") return `Used ${-movement.change}`;
  const was = movement.on_hand_after - movement.change;
  return was === movement.on_hand_after
    ? `Counted: ${movement.on_hand_after}`
    : `Counted: ${movement.on_hand_after} (was ${was})`;
}

/** A whole number of shillings or items from a form field, or null when it's empty. */
export function wholeNumber(value: string): number | null {
  const digits = value.replace(/[^\d]/g, "");
  return digits ? Number(digits) : null;
}
