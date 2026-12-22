import Link from "next/link";

import { cn } from "@/components/ui/cn";
import { Card, EmptyState } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { api, publicApi, type Problem } from "@/lib/api";

import { InboxList } from "./inbox-list";
import { NotificationSettings } from "./notification-settings";

/**
 * A person's inbox (all or unread, newest first, older pages by cursor) and, beside it, how
 * they get notifications: push on this device and gym news by SMS.
 */
export async function InboxView({
  slug,
  base,
  query,
}: {
  slug: string;
  /** This inbox's path, e.g. "/me/inbox". */
  base: string;
  query: Record<string, string | string[] | undefined>;
}) {
  const unread = query.show === "unread";
  const cursor = typeof query.cursor === "string" ? query.cursor : undefined;
  const client = await api(slug);
  const [page, settings, key] = await Promise.all([
    client.GET("/api/v1/my/notifications/", {
      params: {
        query: {
          ...(unread ? { unread: true } : {}),
          ...(cursor ? { cursor } : {}),
          page_size: 30,
        },
      },
    }),
    client.GET("/api/v1/my/notification-settings/"),
    publicApi().GET("/api/v1/public/push-key/"),
  ]);
  const older = page.data?.next ? new URL(page.data.next).searchParams.get("cursor") : null;
  const filterHref = (show: string) => (show === "unread" ? `${base}?show=unread` : base);

  return (
    <div className="flex flex-wrap items-start gap-7">
      <div className="flex min-w-0 flex-[999_1_520px] flex-col gap-4">
        <nav aria-label="Which notifications" className="flex flex-wrap gap-1.5">
          {(["all", "unread"] as const).map((show) => {
            const on = (show === "unread") === unread;
            return (
              <Link
                key={show}
                href={filterHref(show)}
                aria-current={on ? "page" : undefined}
                className={cn(
                  "inline-flex min-h-10 items-center rounded-full border-[1.5px] px-4 text-[13px] font-semibold",
                  on
                    ? "border-lime bg-lime text-on-lime hover:text-on-lime"
                    : "border-line-strong text-ink-soft hover:border-lime hover:text-lime",
                )}
              >
                {show === "unread" ? "Unread" : "All"}
              </Link>
            );
          })}
        </nav>
        {page.error ? (
          <ProblemNotice problem={page.error as Problem} />
        ) : page.data.results.length === 0 ? (
          <Card className="p-8">
            <EmptyState title={unread ? "All read" : "Nothing yet"}>
              {unread
                ? "You've seen everything."
                : "Reminders about your membership, changes to classes and news from the gym show here."}
            </EmptyState>
          </Card>
        ) : (
          <InboxList slug={slug} items={page.data.results} />
        )}
        {older && (
          <Link
            href={`${base}?${new URLSearchParams({ ...(unread ? { show: "unread" } : {}), cursor: older })}`}
            className="self-start text-sm font-semibold"
          >
            Older
          </Link>
        )}
      </div>
      <NotificationSettings
        slug={slug}
        campaignSms={settings.data?.campaign_sms ?? true}
        publicKey={settings.data?.push_available ? (key.data?.public_key ?? "") : ""}
      />
    </div>
  );
}
