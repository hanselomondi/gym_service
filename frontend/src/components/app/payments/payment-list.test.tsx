import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ConfirmProvider } from "@/components/ui/confirm-dialog";
import type { Payment } from "@/lib/api";

const { voidPayment } = vi.hoisted(() => ({ voidPayment: vi.fn() }));
vi.mock("@/app/g/[slug]/payment-actions", () => ({ voidPayment }));

import { PaymentList } from "./payment-list";

const payment = (over: Partial<Payment> = {}) =>
  ({
    id: "pay-1",
    reference: "R1234",
    plan: { name: "Standard" },
    period_count: 1,
    amount_kes: 3500,
    method: "cash",
    state: "paid",
    mpesa_receipt: "",
    failure_reason: "",
    paid_at: "2026-12-02T08:00:00Z",
    created_at: "2026-12-02T07:59:00Z",
    covers_from: "2026-12-02",
    covers_to: "2027-01-01",
    available_transitions: ["void"],
    ...over,
  }) as Payment;

function show(props: Partial<Parameters<typeof PaymentList>[0]> = {}) {
  render(
    <ConfirmProvider>
      <PaymentList payments={[payment()]} {...props} />
    </ConfirmProvider>,
  );
  return userEvent.setup();
}

beforeEach(() => voidPayment.mockReset());

describe("PaymentList", () => {
  it("says when there's nothing, in the caller's words or by default", () => {
    const { rerender } = render(<PaymentList payments={[]} />);
    expect(screen.getByText("No payments yet.")).toBeVisible();
    rerender(<PaymentList payments={[]} empty="Nothing paid." />);
    expect(screen.getByText("Nothing paid.")).toBeVisible();
  });

  it("shows amount, method, what it covered and the state", () => {
    show({
      payments: [
        payment(),
        payment({
          id: "pay-2",
          method: "mpesa_prompt",
          mpesa_receipt: "SLK4H7XY2Q",
          period_count: 3,
          covers_from: null,
          covers_to: null,
          state: "failed",
          failure_reason: "Cancelled on the phone.",
          paid_at: null,
        }),
        payment({
          id: "pay-3",
          method: "bank" as Payment["method"],
          state: "weird" as Payment["state"],
        }),
        payment({ id: "pay-4", state: "failed", failure_reason: "" }),
      ],
    });
    const rows = screen.getAllByRole("listitem");
    expect(rows[0]).toHaveTextContent("KES 3,500 · Cash");
    expect(rows[0]).toHaveTextContent("2 Dec · Standard · 2 Dec – Fri 1 Jan · R1234");
    expect(rows[1]).toHaveTextContent("· M-Pesa SLK4H7XY2Q");
    expect(rows[1]).toHaveTextContent("Standard × 3 · R1234");
    expect(rows[1]).toHaveTextContent("Cancelled on the phone.");
    expect(rows[2]).toHaveTextContent("· bank");
    expect(rows[2]).toHaveTextContent("weird");
    // Without a gym, nobody can void.
    expect(screen.queryByRole("button", { name: "Void" })).not.toBeInTheDocument();
  });

  it("asks why, warns, then voids", async () => {
    voidPayment.mockResolvedValue({ ok: true });
    const user = show({ slug: "ironworks", personName: "Wanjiku" });

    await user.click(screen.getByRole("button", { name: "Void" }));
    const dialog = screen.getByRole("dialog", { name: "Void R1234" });
    expect(dialog).toHaveAccessibleDescription(/KES 3,500 · Cash/);
    await user.click(within(dialog).getByRole("button", { name: "Continue" }));
    expect(within(dialog).getByLabelText("Why (kept in the log)")).toHaveAccessibleDescription(
      "Say why; it's kept in the log.",
    );

    await user.type(within(dialog).getByLabelText("Why (kept in the log)"), " Wrong person ");
    await user.click(within(dialog).getByRole("button", { name: "Continue" }));
    const confirm = await screen.findByRole("dialog", { name: "Void payment R1234?" });
    expect(confirm).toHaveTextContent(
      "The period it paid for are removed from Wanjiku's membership and the paid-until date moves back. This can't be undone.",
    );
    await user.click(within(confirm).getByRole("button", { name: "Void payment" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(voidPayment).toHaveBeenCalledWith("ironworks", "pay-1", "Wrong person");
  });

  it("warns that M-Pesa money must be refunded, and cancelling voids nothing", async () => {
    const user = show({
      slug: "ironworks",
      payments: [payment({ method: "mpesa_code", period_count: 2, amount_kes: 7000 })],
    });
    await user.click(screen.getByRole("button", { name: "Void" }));
    const dialog = screen.getByRole("dialog", { name: "Void R1234" });
    await user.type(within(dialog).getByLabelText("Why (kept in the log)"), "Duplicate");
    await user.click(within(dialog).getByRole("button", { name: "Continue" }));
    const confirm = await screen.findByRole("dialog", { name: "Void payment R1234?" });
    expect(confirm).toHaveTextContent("The 2 periods it paid for are removed and");
    expect(confirm).toHaveTextContent("refund it in M-Pesa");
    await user.click(within(confirm).getByRole("button", { name: "Cancel" }));
    expect(voidPayment).not.toHaveBeenCalled();
  });

  it("shows why voiding failed", async () => {
    voidPayment.mockResolvedValue({ ok: false, problem: { type: "/errors/invalid-transition" } });
    const user = show({
      slug: "ironworks",
      payments: [payment({ method: "bank" as Payment["method"] })],
    });
    await user.click(screen.getByRole("button", { name: "Void" }));
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveAccessibleDescription(/KES 3,500 · bank/);
    await user.type(within(dialog).getByLabelText("Why (kept in the log)"), "Duplicate");
    await user.click(within(dialog).getByRole("button", { name: "Continue" }));
    await user.click(
      within(await screen.findByRole("dialog", { name: /Void payment/ })).getByRole("button", {
        name: "Void payment",
      }),
    );
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "That change isn't possible any more",
    );
  });

  it("closing the form voids nothing", async () => {
    const user = show({ slug: "ironworks" });
    await user.click(screen.getByRole("button", { name: "Void" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(voidPayment).not.toHaveBeenCalled();
  });

  it("offers Void only where the API allows it", () => {
    show({ slug: "ironworks", payments: [payment({ available_transitions: [] })] });
    expect(screen.queryByRole("button", { name: "Void" })).not.toBeInTheDocument();
  });
});
