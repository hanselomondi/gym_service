import type { ReactNode } from "react";

import { Eyebrow, Initials } from "@/components/ui/primitives";

import { Wordmark } from "./brand";
import { LogoutButton } from "./logout-button";
import { TabLinks } from "./tab-links";

/**
 * Instructor and staff frame: gym, their week, their inbox (with the unread count), who is
 * signed in, and Log out. Staff also get the Front desk, where they find members and take payments.
 */
export function StaffShell({
  gymName,
  personName,
  roleLabel,
  frontDesk = false,
  unread = 0,
  children,
}: {
  gymName: string;
  personName: string;
  roleLabel: string;
  frontDesk?: boolean;
  unread?: number;
  children: ReactNode;
}) {
  return (
    <div className="min-h-screen">
      <header className="border-b border-line">
        <div className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-between gap-5 px-8 py-3 max-sm:px-4">
          <div className="flex flex-col gap-1">
            <Wordmark name={gymName} href="/staff" />
            <Eyebrow>{roleLabel}</Eyebrow>
          </div>
          <TabLinks
            label="Staff"
            items={[
              { href: "/staff", label: "My week", exact: true },
              ...(frontDesk ? [{ href: "/staff/desk", label: "Front desk" }] : []),
              { href: "/staff/inventory", label: "Inventory" },
              { href: "/staff/inbox", label: "Inbox", badge: unread, badgeLabel: "unread" },
            ]}
          />
          <div className="flex items-center gap-3">
            <Initials name={personName} />
            <span className="text-sm text-ink-soft max-sm:hidden">{personName}</span>
            <LogoutButton next="/" variant="text" />
          </div>
        </div>
      </header>
      <main className="mx-auto flex max-w-[1200px] flex-col gap-7 px-8 pt-10 pb-20 max-sm:px-4">
        {children}
      </main>
    </div>
  );
}
