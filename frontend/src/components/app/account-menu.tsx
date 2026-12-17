"use client";

import * as Menu from "@radix-ui/react-dropdown-menu";

import { useLogout } from "./logout-button";

/**
 * The cog next to a member's name: account items and Log out.
 * Items for screens that don't exist yet are left out rather than shown dead.
 */
export function AccountMenu({ logoutNext }: { logoutNext: string }) {
  const logout = useLogout(logoutNext);
  return (
    <Menu.Root>
      <Menu.Trigger
        aria-label="Account menu"
        className="inline-flex size-11 items-center justify-center rounded-full border-[1.5px] border-line-strong text-ink-soft hover:border-lime hover:text-lime data-[state=open]:border-lime"
      >
        <svg
          width="20"
          height="20"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="3" />
          <path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-2.9 1.2V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-2.9-1.2l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0-1.2-2.9H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.2-2.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 2.9-1.2V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 2.9 1.2l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0 1.2 2.9H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" />
        </svg>
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content
          align="end"
          sideOffset={10}
          className="z-40 flex w-62 flex-col gap-0.5 rounded-[14px] border border-line-strong bg-surface p-2 shadow-[0_18px_40px_rgba(0,0,0,.5)]"
        >
          {/* Account and notification settings arrive with frontend phases F1/F2.
              Log out runs from onSelect, not a form: the menu closes (and leaves the page)
              as soon as an item is chosen, before a form inside it could submit. */}
          <Menu.Item asChild onSelect={() => void logout()}>
            <button
              type="button"
              className="flex min-h-11 w-full items-center gap-2.5 rounded-[10px] px-3.5 text-left text-sm text-red-soft outline-none data-[highlighted]:bg-surface-raised"
            >
              <svg
                width="16"
                height="16"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                aria-hidden="true"
              >
                <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9" />
              </svg>
              Log out
            </button>
          </Menu.Item>
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
  );
}
