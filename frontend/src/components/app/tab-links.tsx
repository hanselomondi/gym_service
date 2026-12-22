"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/components/ui/cn";

/**
 * Header tabs that are links: the current one is underlined in lime. A `badge` shows a
 * count (e.g. unread notifications), described by `badgeLabel` for screen readers.
 */
export function TabLinks({
  items,
  label,
}: {
  items: Array<{
    href: string;
    label: string;
    exact?: boolean;
    badge?: number;
    badgeLabel?: string;
  }>;
  label: string;
}) {
  const pathname = usePathname();
  return (
    <nav aria-label={label} className="flex gap-7">
      {items.map((item) => {
        const active = item.exact ? pathname === item.href : pathname.startsWith(item.href);
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "inline-flex min-h-11 items-center gap-2 border-b-2 px-1 text-sm font-medium",
              active ? "border-lime text-ink" : "border-transparent text-ink-soft hover:text-ink",
            )}
          >
            {item.label}
            {item.badge ? (
              <span className="min-w-5 rounded-full bg-lime px-1.5 py-0.5 text-center font-mono text-[11px] font-semibold text-on-lime">
                {item.badge}
                <span className="sr-only"> {item.badgeLabel ?? "new"}</span>
              </span>
            ) : null}
          </Link>
        );
      })}
    </nav>
  );
}
