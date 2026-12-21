import type { ComponentProps, ReactNode } from "react";

import { cn } from "./cn";

const control =
  "min-h-12 rounded-xl border-[1.5px] border-line-strong bg-field px-4 text-[15px] text-ink placeholder:text-faint focus:border-lime focus:outline-none";

/** A labelled input. Every field has a visible label tied to it by id. */
export function TextField({
  id,
  label,
  hint,
  className,
  ...props
}: ComponentProps<"input"> & { id: string; label: string; hint?: ReactNode }) {
  return (
    <div className="flex flex-col gap-2">
      <label htmlFor={id} className="text-[13px] font-semibold text-ink-soft">
        {label}
      </label>
      <input id={id} className={cn(control, className)} {...props} />
      {hint && <p className="m-0 text-xs text-faint">{hint}</p>}
    </div>
  );
}

export function SelectField({
  id,
  label,
  children,
  className,
  ...props
}: ComponentProps<"select"> & { id: string; label: string }) {
  return (
    <div className="flex flex-col gap-2">
      <label htmlFor={id} className="text-[13px] font-semibold text-ink-soft">
        {label}
      </label>
      <select id={id} className={cn(control, "px-3", className)} {...props}>
        {children}
      </select>
    </div>
  );
}

/** A labelled multi-line input, styled like TextField. */
export function TextAreaField({
  id,
  label,
  className,
  ...props
}: ComponentProps<"textarea"> & { id: string; label: string }) {
  return (
    <div className="flex flex-col gap-2">
      <label htmlFor={id} className="text-[13px] font-semibold text-ink-soft">
        {label}
      </label>
      <textarea id={id} className={cn(control, "py-3 leading-relaxed", className)} {...props} />
    </div>
  );
}
