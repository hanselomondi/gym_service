"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { createContext, type ReactNode, useCallback, useContext, useRef, useState } from "react";

import { Button } from "./button";

/**
 * Every dangerous or irreversible action asks first: a dialog says what will happen and
 * offers Confirm or Cancel. `danger` makes the confirm button red, for actions that can't
 * be undone or that cut someone off.
 *
 *   const confirm = useConfirm();
 *   if (await confirm({ title: "Deactivate Wanjiku?", body: "…", confirmLabel: "Deactivate", danger: true })) {
 *     await deactivate();
 *   }
 */
export type ConfirmOptions = {
  title: string;
  body: ReactNode;
  confirmLabel: string;
  cancelLabel?: string;
  danger?: boolean;
};

type Confirm = (options: ConfirmOptions) => Promise<boolean>;

const ConfirmContext = createContext<Confirm | null>(null);

export function ConfirmProvider({ children }: { children: ReactNode }) {
  const [options, setOptions] = useState<ConfirmOptions | null>(null);
  const resolver = useRef<((answer: boolean) => void) | null>(null);

  const confirm = useCallback<Confirm>((next) => {
    resolver.current?.(false); // a new question cancels any unanswered one
    setOptions(next);
    return new Promise<boolean>((resolve) => {
      resolver.current = resolve;
    });
  }, []);

  const answer = (value: boolean) => {
    resolver.current?.(value);
    resolver.current = null;
    setOptions(null);
  };

  return (
    <ConfirmContext.Provider value={confirm}>
      {children}
      <Dialog.Root open={options !== null} onOpenChange={(open) => !open && answer(false)}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-[rgba(5,6,4,.72)]" />
          <Dialog.Content className="fixed top-1/2 left-1/2 z-50 flex w-[calc(100%-32px)] max-w-[460px] -translate-x-1/2 -translate-y-1/2 flex-col gap-4 rounded-[18px] border border-line-strong bg-surface p-7 shadow-[0_24px_60px_rgba(0,0,0,.6)]">
            <Dialog.Title className="m-0 display text-[26px]">{options?.title}</Dialog.Title>
            <Dialog.Description asChild>
              <div className="text-[15px] leading-relaxed text-ink-soft">{options?.body}</div>
            </Dialog.Description>
            <div className="mt-1.5 flex flex-wrap justify-end gap-2.5">
              <Button variant="ghost" onClick={() => answer(false)}>
                {options?.cancelLabel ?? "Cancel"}
              </Button>
              <Button variant={options?.danger ? "danger" : "primary"} onClick={() => answer(true)}>
                {options?.confirmLabel}
              </Button>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </ConfirmContext.Provider>
  );
}

export function useConfirm(): Confirm {
  const confirm = useContext(ConfirmContext);
  if (!confirm) throw new Error("useConfirm must be used inside <ConfirmProvider>");
  return confirm;
}
