import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { ConfirmProvider, useConfirm } from "./confirm-dialog";

function Harness({ danger = false }: { danger?: boolean }) {
  const confirm = useConfirm();
  const [answer, setAnswer] = useState("none");
  return (
    <>
      <button
        onClick={async () =>
          setAnswer(
            String(
              await confirm({
                title: "Deactivate Wanjiku?",
                body: "She can't use the app until reactivated.",
                confirmLabel: "Deactivate",
                danger,
              }),
            ),
          )
        }
      >
        Ask
      </button>
      <output>{answer}</output>
    </>
  );
}

function setup(danger?: boolean) {
  render(
    <ConfirmProvider>
      <Harness danger={danger} />
    </ConfirmProvider>,
  );
  return userEvent.setup();
}

describe("confirm dialog", () => {
  it("says what will happen and resolves true on confirm", async () => {
    const user = setup();
    await user.click(screen.getByRole("button", { name: "Ask" }));
    const dialog = screen.getByRole("dialog", { name: "Deactivate Wanjiku?" });
    expect(dialog).toHaveTextContent("She can't use the app until reactivated.");
    await user.click(screen.getByRole("button", { name: "Deactivate" }));
    expect(screen.getByRole("status")).toHaveTextContent("true");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("resolves false on Cancel, so nothing happens", async () => {
    const user = setup();
    await user.click(screen.getByRole("button", { name: "Ask" }));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByRole("status")).toHaveTextContent("false");
  });

  it("resolves false on Escape", async () => {
    const user = setup();
    await user.click(screen.getByRole("button", { name: "Ask" }));
    await user.keyboard("{Escape}");
    expect(screen.getByRole("status")).toHaveTextContent("false");
  });

  it("uses the red button for dangerous actions", async () => {
    const user = setup(true);
    await user.click(screen.getByRole("button", { name: "Ask" }));
    expect(screen.getByRole("button", { name: "Deactivate" })).toHaveClass("bg-red");
  });

  it("must be used inside the provider", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    expect(() => render(<Harness />)).toThrow("useConfirm must be used inside <ConfirmProvider>");
    vi.mocked(console.error).mockRestore();
  });
});
