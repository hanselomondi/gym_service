"use client";

import type { FormEvent } from "react";

import { cn } from "@/components/ui/cn";
import { useConfirm } from "@/components/ui/confirm-dialog";

function LogoutIcon() {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      aria-hidden="true"
    >
      <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9" />
    </svg>
  );
}

/** Post to /logout from a form made on the spot, so it doesn't matter if the element
 * that asked (a menu item, say) has gone from the page by the time the person confirms. */
function postLogout(next: string) {
  const form = document.createElement("form");
  form.method = "post";
  form.action = "/logout";
  const field = document.createElement("input");
  field.type = "hidden";
  field.name = "next";
  field.value = next;
  form.append(field);
  document.body.append(form);
  form.submit();
}

/**
 * Returns a function that asks first, then logs out of the app and Keycloak and returns
 * to `next`.
 */
export function useLogout(next: string) {
  const confirm = useConfirm();
  return async () => {
    const ok = await confirm({
      title: "Log out?",
      body: "You'll need your password to sign in again on this device.",
      confirmLabel: "Log out",
    });
    if (ok) postLogout(next);
  };
}

/**
 * Log out, after a confirmation, then return to `next` (usually the gym's public site).
 * The form keeps `action="/logout"`, so it still works (without asking) before
 * JavaScript has loaded.
 */
export function LogoutButton({
  next,
  variant = "icon",
  className,
}: {
  next: string;
  variant?: "icon" | "text";
  className?: string;
}) {
  const logout = useLogout(next);
  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void logout();
  };
  return (
    <form action="/logout" method="post" onSubmit={onSubmit}>
      <input type="hidden" name="next" value={next} />
      {variant === "icon" && (
        <button
          type="submit"
          aria-label="Log out"
          title="Log out"
          className={cn(
            "inline-flex size-10 flex-none items-center justify-center rounded-full border-[1.5px] border-line-strong text-ink-soft hover:border-lime hover:text-lime",
            className,
          )}
        >
          <LogoutIcon />
        </button>
      )}
      {variant === "text" && (
        <button
          type="submit"
          className={cn(
            "inline-flex min-h-11 items-center gap-2 rounded-full border-[1.5px] border-line-strong px-5 font-display text-[13px] font-extrabold tracking-[0.05em] text-ink uppercase [font-stretch:115%] hover:border-lime hover:text-lime",
            className,
          )}
        >
          Log out
        </button>
      )}
    </form>
  );
}
