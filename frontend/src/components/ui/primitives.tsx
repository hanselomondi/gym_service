import type { ComponentProps, ReactNode } from "react";

import { cn } from "./cn";

/** A separate object on the page: a hairline border on the raised surface. */
export function Card({ className, ...props }: ComponentProps<"div">) {
  return (
    <div className={cn("rounded-[18px] border border-line bg-surface", className)} {...props} />
  );
}

/** Small mono label that sits above a heading or a value. */
export function Eyebrow({ className, ...props }: ComponentProps<"span">) {
  return <span className={cn("eyebrow", className)} {...props} />;
}

const headingSizes = {
  hero: "text-[clamp(48px,8.4vw,124px)]",
  page: "text-[46px]",
  section: "text-[clamp(38px,5vw,68px)]",
  card: "text-2xl",
  small: "text-[22px]",
} as const;

/** Wide uppercase headline. `as` sets the heading level; `size` sets the look. */
export function Heading({
  as: Tag = "h2",
  size = "card",
  className,
  ...props
}: ComponentProps<"h2"> & {
  as?: "h1" | "h2" | "h3";
  size?: keyof typeof headingSizes;
}) {
  return (
    <Tag className={cn("m-0 display text-balance", headingSizes[size], className)} {...props} />
  );
}

/** Label/value pairs, e.g. contact details in a detail panel. */
export function KeyValue({ items }: { items: Array<[label: string, value: ReactNode]> }) {
  return (
    <dl className="m-0 grid grid-cols-[88px_minmax(0,1fr)] gap-x-3.5 gap-y-2.5 text-sm">
      {items.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-muted">{label}</dt>
          <dd className="m-0 min-w-0 break-words">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Stand-in for a photo that hasn't been supplied yet. Says which shot belongs here. */
export function PhotoPlaceholder({
  label,
  className,
  children,
}: {
  label: string;
  className?: string;
  children?: ReactNode;
}) {
  return (
    <div
      className={cn(
        "relative overflow-hidden bg-[radial-gradient(120%_90%_at_30%_20%,#2b2f24_0%,#15170f_55%,#0b0c0a_100%)]",
        "after:pointer-events-none after:absolute after:inset-0 after:bg-[repeating-linear-gradient(135deg,rgba(255,255,255,.025)_0_2px,transparent_2px_14px)]",
        className,
      )}
    >
      <span className="absolute bottom-3.5 left-4 z-10 font-mono text-[11px] tracking-[0.08em] text-faint uppercase">
        Photo · {label}
      </span>
      {children}
    </div>
  );
}

/** What a list or panel shows when there is nothing in it yet. */
export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-2 px-1 py-8">
      <p className="m-0 text-base font-semibold text-ink">{title}</p>
      {children && (
        <p className="m-0 max-w-[52ch] text-sm leading-relaxed text-muted">{children}</p>
      )}
    </div>
  );
}

/** Round avatar with initials. Decorative: the name is always shown next to it. */
export function Initials({ name, size = "md" }: { name: string; size?: "md" | "lg" }) {
  const initials = name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((word) => word[0]?.toUpperCase())
    .join("");
  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-flex flex-none items-center justify-center rounded-full bg-placeholder font-semibold",
        size === "md" ? "size-9 text-xs" : "size-13 text-base",
      )}
    >
      {initials || "?"}
    </span>
  );
}
