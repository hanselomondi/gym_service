import { cn } from "@/components/ui/cn";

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

/**
 * Logs out of the app and Keycloak, then returns to `next` (usually the gym's public site).
 * A plain form POST, so it works before any JavaScript has loaded. Logging out is easy to
 * undo, so it doesn't ask for confirmation.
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
  return (
    <form action="/logout" method="post">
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
