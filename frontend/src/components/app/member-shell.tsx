import type { ReactNode } from "react";

import { Initials } from "@/components/ui/primitives";

import { AccountMenu } from "./account-menu";
import { Wordmark } from "./brand";
import { TabLinks } from "./tab-links";

/**
 * Member frame: header with the gym, the member's tabs and their account menu.
 * The Inbox tab shows how many notifications are unread.
 */
export function MemberShell({
  gymName,
  personName,
  unread = 0,
  children,
}: {
  gymName: string;
  personName: string;
  unread?: number;
  children: ReactNode;
}) {
  const base = "/me";
  return (
    <div className="min-h-screen">
      <header className="border-b border-line">
        <div className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-between gap-5 px-8 py-3 max-sm:px-4">
          <Wordmark name={gymName} href={base} />
          <TabLinks
            label="Member"
            items={[
              { href: base, label: "Home", exact: true },
              { href: `${base}/classes`, label: "Classes" },
              { href: `${base}/events`, label: "Events" },
              { href: `${base}/inbox`, label: "Inbox", badge: unread, badgeLabel: "unread" },
            ]}
          />
          <div className="flex items-center gap-3">
            <Initials name={personName} />
            <span className="text-sm text-ink-soft max-sm:hidden">{personName}</span>
            <AccountMenu logoutNext="/" />
          </div>
        </div>
      </header>
      <main className="mx-auto flex max-w-[1200px] flex-col gap-7 px-8 pt-10 pb-20 max-sm:px-4">
        {children}
      </main>
    </div>
  );
}
