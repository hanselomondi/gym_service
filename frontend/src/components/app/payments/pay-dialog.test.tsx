import { act, configure, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ConfirmProvider } from "@/components/ui/confirm-dialog";
import { PROMPT_POLL_MS, PROMPT_WAIT_MS } from "@/lib/payments";

const actions = vi.hoisted(() => ({
  quotePayment: vi.fn(),
  recordPayment: vi.fn(),
  sendPrompt: vi.fn(),
  checkPayment: vi.fn(),
}));
vi.mock("@/app/g/[slug]/payment-actions", () => actions);

// Every wait below is for something visible on screen; on a busy CI machine a dialog can
// take longer than the 1 s default to settle, which is slowness, not failure.
configure({ asyncUtilTimeout: 5_000 });
vi.setConfig({ testTimeout: 20_000 });

import { PayDialog, type PayMode } from "./pay-dialog";

const plan = (id: string, name: string, price: number, unit = "month") => ({
  id,
  name,
  category: "standard",
  duration_count: 1,
  duration_unit: unit,
  price_kes: price,
  max_seats: 1,
  eligibility: "",
});
const standard = plan("p-std", "Standard", 3500);
const student = plan("p-stu", "Student", 2500);

function quoteFor(p = standard, count = 1, extra: object = {}) {
  return {
    ok: true,
    data: {
      quote: {
        plan: p,
        period_count: count,
        price_kes: p.price_kes,
        amount_kes: p.price_kes * count,
        starts_on: "2026-12-20",
        ends_on: "2027-01-19",
      },
      problem: "",
      default_plan: standard.id,
      options: [
        { plan: standard, available: true, reason: "" },
        { plan: student, available: true, reason: "" },
        { plan: plan("p-fam", "Family", 9000), available: false, reason: "Needs Four Seats" },
      ],
      max_periods: 3,
      mpesa_enabled: true,
      ...extra,
    },
  };
}

const payment = (over: object = {}) => ({
  id: "pay-1",
  reference: "R1234",
  amount_kes: 3500,
  phone_number: "+254712345678",
  mpesa_receipt: "",
  failure_reason: "",
  covers_to: null,
  state: "pending",
  ...over,
});

const subscription = { subscription: "sub-1" };

function open(mode: PayMode, props: Partial<Parameters<typeof PayDialog>[0]> = {}) {
  render(
    <ConfirmProvider>
      <PayDialog slug="ironworks" who={subscription} mode={mode} personName="Wanjiku" {...props} />
    </ConfirmProvider>,
  );
  return userEvent.setup();
}

/**
 * The price shows as soon as the quote is back, but the form stays busy (Continue disabled)
 * until React finishes the quote's transition, a moment later. Wait for that, as a person
 * would, before acting.
 */
async function settled(dialog: HTMLElement) {
  await waitFor(() => {
    expect(dialog.querySelector('[aria-busy="true"]')).toBeNull();
    expect(within(dialog).queryByText("Working out the price…")).toBeNull();
  });
}

async function start(user: ReturnType<typeof userEvent.setup>, trigger: string) {
  await user.click(screen.getByRole("button", { name: trigger }));
  const dialog = screen.getByRole("dialog");
  await within(dialog).findByText("KES 3,500");
  await settled(dialog);
  return dialog;
}

/** Click Continue once the form has settled and it can be pressed. */
async function clickContinue(user: ReturnType<typeof userEvent.setup>, dialog: HTMLElement) {
  await settled(dialog);
  const button = within(dialog).getByRole("button", { name: "Continue" });
  await waitFor(() => expect(button).toBeEnabled());
  await user.click(button);
}

async function confirmWith(
  user: ReturnType<typeof userEvent.setup>,
  title: RegExp,
  label: string,
  body?: string,
) {
  const dialog = await screen.findByRole("dialog", { name: title });
  if (body) expect(dialog).toHaveTextContent(body);
  await user.click(within(dialog).getByRole("button", { name: label }));
}

beforeEach(() => {
  // Reset, not clear: queued once-answers must not leak into the next test.
  vi.resetAllMocks();
  actions.quotePayment.mockImplementation(async (_s, _w, choice) =>
    quoteFor(choice.plan === student.id ? student : standard, choice.period_count),
  );
});

afterEach(() => {
  vi.useRealTimers();
});

/**
 * Fake only the poll's clock (setInterval and Date): checks with M-Pesa happen exactly when
 * a test calls `poll()`, never on their own. Testing Library's waits and user-event keep
 * real timeouts, so they behave as they do everywhere else.
 */
function fakePollClock() {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "Date"] });
}

/** Move the clock on by `ms` (one poll by default), running each check that falls due. */
async function poll(ms = PROMPT_POLL_MS) {
  await act(() => vi.advanceTimersByTimeAsync(ms));
}

/** A check whose answer the test gives later, so "still checking" can be observed. */
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => (resolve = r));
  return { promise, resolve };
}

describe("recording cash", () => {
  it("quotes the default plan, asks, and records the quoted amount", async () => {
    actions.recordPayment.mockResolvedValue({ ok: true, data: payment({ state: "paid" }) });
    const user = open("cash");
    const dialog = await start(user, "Record cash");

    expect(within(dialog).getByRole("heading", { name: "Record a cash payment" })).toBeVisible();
    expect(within(dialog).getByText(/for Wanjiku\.$/)).toBeVisible();
    expect(
      within(dialog).getByRole("option", { name: /Family .*\(needs four seats\)/ }),
    ).toBeDisabled();
    expect(actions.quotePayment).toHaveBeenCalledWith("ironworks", subscription, {
      plan: null,
      period_count: 1,
    });

    await clickContinue(user, dialog);
    await confirmWith(user, /Received KES 3,500 in cash\?/, "Yes, received KES 3,500");

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(actions.recordPayment).toHaveBeenCalledWith("ironworks", {
      plan: standard.id,
      period_count: 1,
      subscription: "sub-1",
      method: "cash",
      amount_kes: 3500,
    });
  });

  it("re-prices when the plan or length changes", async () => {
    const user = open("cash");
    const dialog = await start(user, "Record cash");

    await user.selectOptions(within(dialog).getByLabelText("How long"), "3");
    await within(dialog).findByText("KES 10,500");
    await user.selectOptions(within(dialog).getByLabelText("Plan"), student.id);
    await within(dialog).findByText("KES 2,500");
    expect(actions.quotePayment).toHaveBeenLastCalledWith("ironworks", subscription, {
      plan: student.id,
      period_count: 1,
    });
  });

  it("cancelling the confirmation records nothing", async () => {
    const user = open("cash");
    const dialog = await start(user, "Record cash");
    await clickContinue(user, dialog);
    await confirmWith(user, /Received/, "Cancel");
    expect(actions.recordPayment).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog", { name: "Record a cash payment" })).toBeVisible();
  });

  it("shows field errors from the API and re-quotes", async () => {
    actions.recordPayment.mockResolvedValue({
      ok: false,
      problem: { status: 400, errors: { amount_kes: ["The price changed."], plan: ["Retired."] } },
    });
    const user = open("cash");
    const dialog = await start(user, "Record cash");
    await user.selectOptions(within(dialog).getByLabelText("How long"), "2");
    await within(dialog).findByText("KES 7,000");
    await clickContinue(user, dialog);
    await confirmWith(user, /Received/, "Yes, received KES 7,000");

    expect(await within(dialog).findByText("Retired.")).toBeVisible();
    expect(within(dialog).queryByRole("alert")).not.toBeInTheDocument();
    expect(actions.quotePayment).toHaveBeenLastCalledWith("ironworks", subscription, {
      plan: standard.id,
      period_count: 2,
    });
  });

  it("shows a problem without field errors", async () => {
    actions.recordPayment.mockResolvedValue({
      ok: false,
      problem: { type: "/errors/forbidden", status: 403 },
    });
    const user = open("cash");
    const dialog = await start(user, "Record cash");
    await clickContinue(user, dialog);
    await confirmWith(user, /Received/, "Yes, received KES 3,500");
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("You can't do that here");
  });
});

describe("closing", () => {
  it("Cancel closes the form without asking anything", async () => {
    const user = open("cash");
    const dialog = await start(user, "Record cash");
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(actions.recordPayment).not.toHaveBeenCalled();
  });
});

describe("recording an M-Pesa code", () => {
  it("checks the code, then records it", async () => {
    actions.recordPayment.mockResolvedValue({ ok: true, data: payment() });
    const user = open("code", { triggerVariant: "ghost" });
    const dialog = await start(user, "Record M-Pesa code");

    await clickContinue(user, dialog);
    expect(within(dialog).getByLabelText("M-Pesa code")).toHaveAccessibleDescription(
      /10 letters and digits/,
    );

    await user.type(within(dialog).getByLabelText("M-Pesa code"), "slk4h7xy2q");
    await clickContinue(user, dialog);
    await confirmWith(user, /Record M-Pesa SLK4H7XY2Q\?/, "Record payment");

    await waitFor(() => expect(actions.recordPayment).toHaveBeenCalled());
    expect(actions.recordPayment.mock.calls[0][1]).toMatchObject({
      method: "mpesa_code",
      mpesa_receipt: "SLK4H7XY2Q",
    });
  });
});

describe("quotes that can't be paid", () => {
  it("says why there's no price", async () => {
    actions.quotePayment.mockResolvedValue({
      ok: true,
      data: { ...quoteFor().data, quote: null, problem: "Add student proof first." },
    });
    const user = open("cash");
    await user.click(screen.getByRole("button", { name: "Record cash" }));
    const dialog = screen.getByRole("dialog");
    expect(await within(dialog).findByText("Add student proof first.")).toBeVisible();
    expect(within(dialog).getByRole("button", { name: "Continue" })).toBeDisabled();
  });

  it("shows the lengths as numbers when the default plan isn't offered", async () => {
    actions.quotePayment.mockResolvedValue({
      ok: true,
      data: { ...quoteFor().data, quote: null, default_plan: "gone", problem: "Choose a plan." },
    });
    const user = open("cash");
    await user.click(screen.getByRole("button", { name: "Record cash" }));
    const dialog = screen.getByRole("dialog");
    await within(dialog).findByText("Choose a plan.");
    expect(within(dialog).getByRole("option", { name: "2" })).toBeInTheDocument();
  });

  it("asks for a price without a plan while none is chosen", async () => {
    actions.quotePayment.mockResolvedValue({
      ok: true,
      data: { ...quoteFor().data, quote: null, default_plan: "", problem: "Choose a plan." },
    });
    const user = open("cash");
    await user.click(screen.getByRole("button", { name: "Record cash" }));
    const dialog = screen.getByRole("dialog");
    await within(dialog).findByText("Choose a plan.");
    await user.selectOptions(within(dialog).getByLabelText("How long"), "2");
    await waitFor(() =>
      expect(actions.quotePayment).toHaveBeenLastCalledWith("ironworks", subscription, {
        plan: null,
        period_count: 2,
      }),
    );
  });

  it("shows a quote error", async () => {
    actions.quotePayment.mockResolvedValue({ ok: false, problem: { title: "Down", detail: "" } });
    const user = open("cash");
    await user.click(screen.getByRole("button", { name: "Record cash" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Down");
    // Once it stops working out the price, the price line is left empty.
    await settled(screen.getByRole("dialog"));
    expect(screen.getByText("", { selector: "p.text-muted" })).toBeInTheDocument();
  });

  it("does nothing on submit before there's a price", async () => {
    let resolve: (v: unknown) => void = () => {};
    actions.quotePayment.mockReturnValue(new Promise((r) => (resolve = r)));
    const user = open("cash");
    await user.click(screen.getByRole("button", { name: "Record cash" }));
    expect(screen.getByText("Working out the price…")).toBeVisible();
    screen.getByRole("dialog").querySelector("form")!.requestSubmit();
    expect(screen.queryByRole("dialog", { name: /Received/ })).not.toBeInTheDocument();
    resolve(quoteFor());
    await screen.findByText("KES 3,500");
  });
});

describe("M-Pesa prompts", () => {
  beforeEach(fakePollClock);

  it("staff: needs a phone, sends the prompt, then shows it was paid", async () => {
    actions.sendPrompt.mockResolvedValue({ ok: true, data: payment() });
    const firstCheck = deferred<unknown>();
    actions.checkPayment.mockReturnValueOnce(firstCheck.promise).mockResolvedValue({
      ok: true,
      data: payment({ state: "paid", mpesa_receipt: "SLK4H7XY2Q", covers_to: "2027-01-19" }),
    });
    const user = open("prompt");
    const dialog = await start(user, "Send M-Pesa prompt");
    expect(within(dialog).getByRole("heading", { name: "Send an M-Pesa prompt" })).toBeVisible();

    await clickContinue(user, dialog);
    expect(within(dialog).getByLabelText("M-Pesa phone number")).toHaveAccessibleDescription(
      "Enter the phone number to prompt.",
    );
    await user.type(within(dialog).getByLabelText("M-Pesa phone number"), " 0712345678 ");
    await clickContinue(user, dialog);
    await confirmWith(
      user,
      /Send a KES 3,500 M-Pesa request\?/,
      "Send request",
      "Wanjiku's phone ( 0712345678 ) gets an M-Pesa prompt",
    );

    expect(await screen.findByRole("dialog", { name: "Waiting for M-Pesa" })).toHaveTextContent(
      "A prompt for KES 3,500 went to 0712 345 678.",
    );
    expect(actions.sendPrompt).toHaveBeenCalledWith("ironworks", subscription, {
      plan: standard.id,
      period_count: 1,
      phone_number: "0712345678",
    });

    // The first check is still out when the next poll comes round: no second request.
    await poll();
    await poll();
    expect(actions.checkPayment).toHaveBeenCalledTimes(1);
    // That check fails to get an answer; the dialog keeps waiting.
    await act(async () => firstCheck.resolve({ ok: false, problem: {} }));
    expect(screen.getByRole("dialog", { name: "Waiting for M-Pesa" })).toBeVisible();

    await poll();
    const paid = await screen.findByRole("dialog", { name: "Paid" });
    expect(actions.checkPayment).toHaveBeenCalledTimes(2);
    expect(paid).toHaveTextContent(
      "KES 3,500 received (M-Pesa SLK4H7XY2Q). Paid up to Tue 19 Jan. Receipt R1234.",
    );
    await user.click(within(paid).getByRole("button", { name: "Done" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("member: a failed prompt can be tried again", async () => {
    actions.sendPrompt
      .mockResolvedValueOnce({ ok: false, problem: { title: "M-Pesa is down", detail: "" } })
      .mockResolvedValue({ ok: true, data: payment() });
    actions.checkPayment.mockResolvedValue({
      ok: true,
      data: payment({ state: "failed", failure_reason: "" }),
    });
    const user = open("prompt", { who: "me", defaultPhone: "+254712345678" });
    const dialog = await start(user, "Pay with M-Pesa");
    expect(within(dialog).getByLabelText("M-Pesa phone number")).toHaveValue("0712 345 678");
    expect(within(dialog).getByText("Change it to pay from another phone.")).toBeVisible();
    expect(within(dialog).getByText(/Paying early adds/)).toBeVisible();

    await clickContinue(user, dialog);
    await confirmWith(
      user,
      /M-Pesa request/,
      "Send request",
      "Your phone (0712 345 678) gets an M-Pesa prompt.",
    );
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("M-Pesa is down");

    await clickContinue(user, dialog);
    await confirmWith(user, /M-Pesa request/, "Send request");
    expect(await screen.findByRole("dialog", { name: "Check your phone" })).toHaveTextContent(
      "Enter your M-Pesa PIN in the prompt on 0712 345 678 to pay KES 3,500.",
    );

    await poll();
    const failed = await screen.findByRole("dialog", { name: "Not paid" });
    expect(failed).toHaveTextContent("M-Pesa didn't take the payment.");
    await user.click(within(failed).getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("dialog", { name: "Pay with M-Pesa" })).toBeVisible();
  });

  it("member without a phone on file: keeps waiting, then says it's slow", async () => {
    actions.sendPrompt.mockResolvedValue({ ok: true, data: payment({ phone_number: "" }) });
    actions.checkPayment.mockResolvedValue({ ok: true, data: payment() });
    const user = open("prompt", { who: "me" });
    const dialog = await start(user, "Pay with M-Pesa");
    expect(within(dialog).getByText("The phone that gets the M-Pesa prompt.")).toBeVisible();
    expect(within(dialog).getByText(/to Tue 19 Jan\.$/)).toBeVisible();

    await clickContinue(user, dialog);
    await confirmWith(user, /M-Pesa request/, "Send request", "Your phone gets an M-Pesa prompt.");
    expect(actions.sendPrompt.mock.calls[0][2]).not.toHaveProperty("phone_number");
    await screen.findByRole("dialog", { name: "Check your phone" });

    // Unanswered, but within the wait: still waiting.
    await poll();
    expect(actions.checkPayment).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("dialog", { name: "Check your phone" })).toBeVisible();

    // Past the wait: suggest checking back later.
    await poll(PROMPT_WAIT_MS);
    const slow = await screen.findByRole("dialog", { name: "Still waiting" });
    await user.click(within(slow).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("a failed prompt shows M-Pesa's reason", async () => {
    actions.sendPrompt.mockResolvedValue({ ok: true, data: payment() });
    actions.checkPayment.mockResolvedValue({
      ok: true,
      data: payment({ state: "failed", failure_reason: "You cancelled the request." }),
    });
    const user = open("prompt", { who: "me" });
    const dialog = await start(user, "Pay with M-Pesa");
    await user.type(within(dialog).getByLabelText("M-Pesa phone number"), "0712345678");
    await clickContinue(user, dialog);
    await confirmWith(user, /M-Pesa request/, "Send request");
    await screen.findByRole("dialog", { name: "Check your phone" });

    await poll();
    expect(await screen.findByRole("dialog", { name: "Not paid" })).toHaveTextContent(
      "You cancelled the request.",
    );
  });

  it("a paid prompt without a receipt or dates still says so", async () => {
    actions.sendPrompt.mockResolvedValue({ ok: true, data: payment() });
    actions.checkPayment.mockResolvedValue({ ok: true, data: payment({ state: "paid" }) });
    const user = open("prompt", { who: "me", defaultPhone: "+254712345678" });
    const dialog = await start(user, "Pay with M-Pesa");
    await clickContinue(user, dialog);
    await confirmWith(user, /M-Pesa request/, "Send request");
    await screen.findByRole("dialog", { name: "Check your phone" });

    await poll();
    expect(await screen.findByRole("dialog", { name: "Paid" })).toHaveTextContent(
      "KES 3,500 received. Receipt R1234.",
    );
  });

  it.each([
    ["me" as const, "Pay at the front desk."],
    [subscription, "Record cash or an M-Pesa code instead."],
  ])("when the gym has no M-Pesa (%o) it says what to do instead", async (who, advice) => {
    actions.quotePayment.mockResolvedValue(quoteFor(standard, 1, { mpesa_enabled: false }));
    const user = open("prompt", { who });
    const dialog = await start(user, who === "me" ? "Pay with M-Pesa" : "Send M-Pesa prompt");
    expect(within(dialog).getByText(new RegExp(advice))).toBeVisible();
    expect(within(dialog).queryByLabelText("M-Pesa phone number")).not.toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Continue" })).toBeDisabled();
  });
});
