import type { ReactNode } from "react";

import { Eyebrow, Initials } from "@/components/ui/primitives";

import { Wordmark } from "./brand";
import { LogoutButton } from "./logout-button";

/** Instructor and staff frame: gym, who is signed in, and Log out. */
export function StaffShell({
  slug,
  gymName,
  personName,
  roleLabel,
  children,
}: {
  slug: string;
  gymName: string;
  personName: string;
  roleLabel: string;
  children: ReactNode;
}) {
  return (
    <div className="min-h-screen">
      <header className="border-b border-line">
        <div className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-between gap-5 px-8 py-3 max-sm:px-4">
          <div className="flex flex-col gap-1">
            <Wordmark name={gymName} href={`/g/${slug}/staff`} />
            <Eyebrow>{roleLabel}</Eyebrow>
          </div>
          <div className="flex items-center gap-3">
            <Initials name={personName} />
            <span className="text-sm text-ink-soft max-sm:hidden">{personName}</span>
            <LogoutButton next={`/g/${slug}`} variant="text" />
          </div>
        </div>
      </header>
      <main className="mx-auto flex max-w-[1200px] flex-col gap-7 px-8 pt-10 pb-20 max-sm:px-4">
        {children}
      </main>
    </div>
  );
}
