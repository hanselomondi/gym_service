import { act, configure, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ConfirmProvider } from "@/components/ui/confirm-dialog";
import { PROMPT_POLL_MS, PROMPT_WAIT_MS } from "@/lib/payments";

const actions = vi.hoisted(() => ({
  joinEvent: vi.fn(),
  leaveEvent: vi.fn(),
  checkEventPayment: vi.fn(),
}));
vi.mock("@/app/g/[slug]/event-actions", () => actions);

configure({ asyncUtilTimeout: 5_000 });
vi.setConfig({ testTimeout: 20_000 });

import { SpotButton } from "./spot-button";

type Props = Parameters<typeof SpotButton>[0];

const free: Props["event"] = {
  id: "ev-1",
  title: "Ngong Hills hike",
  state: "published",
  price_kes: 0,
  spots_left: 5,
  registration_open: true,
  my_registration: null,
  can_join: true,
};
const paidEvent = { ...free, price_kes: 1500 };

const spot = (state: string, payment: object | null = null) =>
  ({ id: "reg-1", state, price_kes: 1500, payment, created_at: "" }) as never;
const payment = (state: string, over: object = {}) => ({
  id: "pay-1",
  reference: "R1",
  amount_kes: 1500,
  method: "mpesa",
  state,
  mpesa_receipt: "",
  failure_reason: "",
  refund_note: "",
  created_at: "",
  ...over,
});

function show(event: Props["event"], props: Partial<Props> = {}) {
  const ui = (e: Props["event"]) => (
    <ConfirmProvider>
      <SpotButton slug="ironworks" event={e} {...props} />
    </ConfirmProvider>
  );
  const view = render(ui(event));
  return { ...view, update: (e: Props["event"]) => view.rerender(ui(e)) };
}

async function confirmWith(name: string) {
  const dialog = await screen.findByRole("dialog", { name: TITLES[name] });
  await userEvent.click(within(dialog).getByRole("button", { name }));
}

const TITLES: Record<string, RegExp> = {
  "Give up my spot": /Give up your spot/,
  "Send request": /Send a KES 1,500 M-Pesa request/,
};

beforeEach(() => {
  vi.resetAllMocks();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("a free event", () => {
  it("takes a spot straight away", async () => {
    actions.joinEvent.mockResolvedValue({
      ok: true,
      data: { ...free, my_registration: spot("going") },
    });
    show(free);
    await userEvent.click(screen.getByRole("button", { name: "I'm going" }));
    expect(actions.joinEvent).toHaveBeenCalledWith("ironworks", "ev-1");
    expect(await screen.findByRole("button", { name: /You're going/ })).toBeInTheDocument();
  });

  it("shows why it couldn't", async () => {
    actions.joinEvent.mockResolvedValue({
      ok: false,
      problem: { title: "This event is full.", status: 409 },
    });
    show(free);
    await userEvent.click(screen.getByRole("button", { name: "I'm going" }));
    expect(await screen.findByText("This event is full.")).toBeInTheDocument();
  });

  it("asks before giving up the spot, and does nothing on cancel", async () => {
    actions.leaveEvent.mockResolvedValue({ ok: true, data: { ...free, my_registration: null } });
    show({ ...free, my_registration: spot("going") });
    const going = screen.getByRole("button", { name: /You're going/ });

    await userEvent.click(going);
    const dialog = await screen.findByRole("dialog", { name: /^(Give up your spot|Send a)/ });
    expect(dialog).toHaveTextContent("Someone else can take it.");
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(actions.leaveEvent).not.toHaveBeenCalled();

    await userEvent.click(going);
    await confirmWith("Give up my spot");
    expect(actions.leaveEvent).toHaveBeenCalledWith("ironworks", "ev-1");
    expect(await screen.findByRole("button", { name: "I'm going" })).toBeInTheDocument();
  });

  it("follows newer data from the page", () => {
    const { update } = show(free);
    update({ ...free, my_registration: spot("going") });
    expect(screen.getByRole("button", { name: /You're going/ })).toBeInTheDocument();
  });
});

describe("a paid event", () => {
  async function startPaying(phone = "0712 345 678") {
    await userEvent.click(screen.getByRole("button", { name: "Pay KES 1,500" }));
    const box = screen.getByLabelText("M-Pesa phone number");
    await userEvent.clear(box);
    if (phone) await userEvent.type(box, phone);
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
  }

  it("needs a phone number", async () => {
    show(paidEvent);
    await startPaying("");
    expect(await screen.findByText("Enter the M-Pesa phone number to prompt.")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("M-Pesa phone number"), "0");
    expect(screen.queryByText("Enter the M-Pesa phone number to prompt.")).not.toBeInTheDocument();
  });

  it("fills in their number, asks, then waits for the phone until M-Pesa answers", async () => {
    actions.joinEvent.mockResolvedValue({
      ok: true,
      data: { ...paidEvent, my_registration: spot("awaiting_payment", payment("pending")) },
    });
    show(paidEvent, { defaultPhone: "+254712345678" });

    await userEvent.click(screen.getByRole("button", { name: "Pay KES 1,500" }));
    expect(screen.getByLabelText("M-Pesa phone number")).toHaveValue("0712 345 678");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    await confirmWith("Send request");
    expect(actions.joinEvent).toHaveBeenCalledWith("ironworks", "ev-1", "0712 345 678");
    expect(await screen.findByRole("status")).toHaveTextContent("Check your phone");
  });

  it("can be closed without paying", async () => {
    show(paidEvent);
    await userEvent.click(screen.getByRole("button", { name: "Pay KES 1,500" }));
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByLabelText("M-Pesa phone number")).not.toBeInTheDocument();
  });

  it("cancelling the confirmation sends nothing", async () => {
    show(paidEvent);
    await startPaying();
    const dialog = await screen.findByRole("dialog", { name: /^(Give up your spot|Send a)/ });
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(actions.joinEvent).not.toHaveBeenCalled();
  });

  it("puts a phone-number error on the field and other problems below the form", async () => {
    actions.joinEvent.mockResolvedValueOnce({
      ok: false,
      problem: {
        title: "Invalid",
        status: 400,
        errors: { phone_number: ["Use a Kenyan number."] },
      },
    });
    actions.joinEvent.mockResolvedValueOnce({
      ok: false,
      problem: { title: "M-Pesa isn't set up for this gym.", status: 409 },
    });
    show(paidEvent);
    await startPaying();
    await confirmWith("Send request");
    expect(await screen.findByText("Use a Kenyan number.")).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Continue" }));
    await confirmWith("Send request");
    expect(await screen.findByText("M-Pesa isn't set up for this gym.")).toBeInTheDocument();
  });

  it("warns there's no refund when giving up a paid spot", async () => {
    show({ ...paidEvent, my_registration: spot("going", payment("paid")) });
    await userEvent.click(screen.getByRole("button", { name: /You're going/ }));
    expect(
      await screen.findByRole("dialog", { name: /^(Give up your spot|Send a)/ }),
    ).toHaveTextContent("Your KES 1,500 isn't refunded.");
  });

  it("says when the last payment failed, with or without a reason", () => {
    const { update } = show({
      ...paidEvent,
      my_registration: spot("lapsed", payment("failed", { failure_reason: "Wrong PIN" })),
    });
    expect(screen.getByText(/didn't go through: Wrong PIN/)).toBeInTheDocument();
    update({ ...paidEvent, my_registration: spot("lapsed", null) });
    expect(screen.getByText(/didn't go through\./)).toBeInTheDocument();
  });
});

describe("waiting for M-Pesa", () => {
  const waiting = { ...paidEvent, my_registration: spot("awaiting_payment", payment("pending")) };

  it("checks every few seconds, shows the spot once paid, and says so when it's slow", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "Date"] });
    actions.checkEventPayment.mockResolvedValue({ ok: true, data: waiting });
    show(waiting);
    expect(screen.getByRole("status")).toHaveTextContent("Check your phone");

    await act(() => vi.advanceTimersByTimeAsync(PROMPT_POLL_MS));
    expect(actions.checkEventPayment).toHaveBeenCalledWith("ironworks", "ev-1");

    actions.checkEventPayment.mockResolvedValue({
      ok: false,
      problem: { title: "x", status: 502 },
    });
    await act(() => vi.advanceTimersByTimeAsync(PROMPT_WAIT_MS));
    expect(screen.getByRole("status")).toHaveTextContent("M-Pesa hasn't answered yet");

    actions.checkEventPayment.mockResolvedValue({
      ok: true,
      data: { ...paidEvent, my_registration: spot("going", payment("paid")) },
    });
    await act(() => vi.advanceTimersByTimeAsync(PROMPT_POLL_MS));
    expect(screen.getByRole("button", { name: /You're going/ })).toBeInTheDocument();
  });

  it("doesn't start another check while one is still out", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "Date"] });
    let finish!: (v: unknown) => void;
    actions.checkEventPayment.mockReturnValue(new Promise((r) => (finish = r)));
    show(waiting);
    await act(() => vi.advanceTimersByTimeAsync(PROMPT_POLL_MS * 3));
    expect(actions.checkEventPayment).toHaveBeenCalledTimes(1);
    await act(async () => finish({ ok: true, data: waiting }));
  });
});

describe("nothing to do", () => {
  it.each([
    [{ ...free, spots_left: 0 }, "Full"],
    [{ ...free, registration_open: false }, "Registration closed"],
    [{ ...free, state: "cancelled" as const }, "Cancelled"],
  ])("%#: %s", (event, label) => {
    show(event);
    expect(screen.getByRole("button", { name: label })).toBeDisabled();
  });

  it("sends lapsed members to renew", () => {
    show({ ...free, can_join: false });
    expect(screen.getByRole("link", { name: "Renew to join" })).toHaveAttribute("href", "/me");
  });
});
