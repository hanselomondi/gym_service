"use client";

import * as Dialog from "@radix-ui/react-dialog";
import type { ReactNode } from "react";

import { Button } from "./button";
import { cn } from "./cn";

/**
 * A form in a dialog: title, description, the form's fields, and Cancel / submit.
 * While `pending`, the dialog can't be closed and both buttons are disabled.
 * Actions that change data still ask `useConfirm()` before they run.
 */
export function FormDialog({
  open,
  onOpenChange,
  trigger,
  title,
  description,
  submitLabel,
  pendingLabel,
  pending,
  submitDisabled = false,
  onSubmit,
  children,
  wide = false,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  trigger?: ReactNode;
  title: string;
  description?: ReactNode;
  submitLabel: string;
  pendingLabel?: string;
  pending: boolean;
  /** Disables only the submit button (e.g. nothing to submit yet); Cancel still works. */
  submitDisabled?: boolean;
  onSubmit: (event: React.FormEvent<HTMLFormElement>) => void;
  children: ReactNode;
  wide?: boolean;
}) {
  return (
    // While saving it can't be closed. It can still open: after a save closes it, the page
    // refresh keeps `pending` true for a moment, and a quick reopen must not be lost.
    <Dialog.Root open={open} onOpenChange={(next) => (next || !pending) && onOpenChange(next)}>
      {trigger && <Dialog.Trigger asChild>{trigger}</Dialog.Trigger>}
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-[rgba(5,6,4,.72)]" />
        <Dialog.Content
          // Radix expects a description; without one, say so explicitly.
          {...(description ? {} : { "aria-describedby": undefined })}
          className={cn(
            "fixed top-1/2 left-1/2 z-40 flex max-h-[calc(100dvh-32px)] w-[calc(100%-32px)] -translate-x-1/2 -translate-y-1/2 flex-col gap-5 overflow-y-auto rounded-[18px] border border-line-strong bg-surface p-7 shadow-[0_24px_60px_rgba(0,0,0,.6)] max-sm:p-5",
            wide ? "max-w-[640px]" : "max-w-[560px]",
          )}
        >
          <div className="flex flex-col gap-1.5">
            <Dialog.Title className="m-0 display text-[26px]">{title}</Dialog.Title>
            {description && (
              <Dialog.Description className="m-0 text-sm leading-relaxed text-ink-soft">
                {description}
              </Dialog.Description>
            )}
          </div>
          <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
            {children}
            <div className="mt-1 flex flex-wrap justify-end gap-2.5">
              <Dialog.Close asChild>
                <Button variant="ghost" disabled={pending}>
                  Cancel
                </Button>
              </Dialog.Close>
              <Button type="submit" disabled={pending || submitDisabled}>
                {pending ? (pendingLabel ?? "Saving…") : submitLabel}
              </Button>
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

/** Wraps a labelled control and shows its error underneath, linked by `${id}-error`. */
export function Field({
  id,
  error,
  children,
}: {
  id: string;
  error?: string;
  children: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      {children}
      {error && <FieldError id={`${id}-error`}>{error}</FieldError>}
    </div>
  );
}

export function FieldError({ id, children }: { id: string; children: ReactNode }) {
  return (
    <p id={id} className="m-0 text-xs font-semibold text-red-soft">
      {children}
    </p>
  );
}

/** Props that tie a control to its error message. */
export function describedBy(id: string, error?: string) {
  return { "aria-invalid": !!error, "aria-describedby": error ? `${id}-error` : undefined };
}
