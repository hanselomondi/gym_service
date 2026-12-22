import type { ReactNode } from "react";

import { Eyebrow, Initials } from "@/components/ui/primitives";

import { Wordmark } from "./brand";
import { LogoutButton } from "./logout-button";
import { NavLinks, type NavItem } from "./nav-links";

/**
 * Admin frame: sidebar (gym, navigation, signed-in admin with Log out) and the page.
 * The sidebar stacks above the content on narrow screens.
 * Navigation lists only screens that exist; later phases add theirs here.
 */
export function AdminShell({
  gymName,
  personName,
  roleLabel,
  visitsWaiting = 0,
  children,
}: {
  gymName: string;
  personName: string;
  roleLabel: string;
  /** New visit requests, shown as a count on "Visit requests". */
  visitsWaiting?: number;
  children: ReactNode;
}) {
  const base = "/admin";
  const nav: NavItem[] = [
    { href: base, label: "Dashboard", icon: "dashboard", exact: true },
    {
      href: `${base}/visits`,
      label: "Visit requests",
      icon: "visits",
      badge: visitsWaiting,
      badgeLabel: "waiting for an answer",
    },
    { href: `${base}/people`, label: "People", icon: "people" },
    { href: `${base}/schedule`, label: "Schedule", icon: "calendar" },
    { href: `${base}/events`, label: "Events", icon: "events" },
    { href: `${base}/inventory`, label: "Inventory", icon: "inventory" },
    { href: `${base}/plans`, label: "Plans", icon: "plans" },
    { href: `${base}/payments`, label: "Payments", icon: "payments" },
    { href: `${base}/notifications`, label: "Notifications", icon: "bell" },
  ];
  return (
    <div className="flex min-h-screen flex-wrap">
      <aside className="flex max-w-full flex-[1_1_240px] flex-col gap-7 border-r border-line px-4.5 py-6.5 lg:sticky lg:top-0 lg:h-screen">
        <div className="flex flex-col gap-1.5 px-2">
          <Wordmark name={gymName} href={base} />
          <Eyebrow>Admin</Eyebrow>
        </div>
        <NavLinks items={nav} label="Admin" />
        <div className="mt-auto flex items-center gap-3 border-t border-line px-2 pt-3">
          <Initials name={personName} />
          <div className="flex min-w-0 flex-1 flex-col">
            <span className="truncate text-sm">{personName}</span>
            <span className="text-xs text-faint">{roleLabel}</span>
          </div>
          <LogoutButton next="/" />
        </div>
      </aside>
      <main className="flex min-w-0 flex-[999_1_640px] flex-col gap-6 px-9 pt-8.5 pb-15 max-sm:px-4">
        {children}
      </main>
    </div>
  );
}
