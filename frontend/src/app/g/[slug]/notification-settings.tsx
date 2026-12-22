"use client";

import { useEffect, useState, useTransition } from "react";

import { Button } from "@/components/ui/button";
import { useConfirm } from "@/components/ui/confirm-dialog";
import { Card } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { keyBytes, pushState, type PushState } from "@/lib/notifications";
import type { Problem } from "@/lib/problem";

import {
  forgetPushSubscription,
  savePushSubscription,
  setCampaignSms,
} from "./notification-actions";

async function readPushState(): Promise<{
  state: PushState;
  subscription: PushSubscription | null;
}> {
  const supported =
    "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  const ios = /iPad|iPhone|iPod/.test(navigator.userAgent);
  const standalone = window.matchMedia("(display-mode: standalone)").matches;
  let subscription: PushSubscription | null = null;
  if (supported) {
    const registration = await navigator.serviceWorker.register("/sw.js");
    subscription = await registration.pushManager.getSubscription();
  }
  const state = pushState({
    supported,
    permission: supported ? Notification.permission : null,
    subscribed: !!subscription,
    ios,
    standalone,
  });
  return { state, subscription };
}

const PUSH_TEXT: Record<PushState, string> = {
  on: "Notifications are on for this device.",
  off: "Get a notification on this device when something changes.",
  blocked:
    "This browser blocks notifications from the gym. Allow them in the browser's site settings.",
  unsupported: "This browser can't show notifications. Check the inbox here instead.",
  install:
    "On an iPhone, add this app to your home screen first: tap Share, then Add to Home Screen, and open it from there.",
};

/** Push on this device, and whether the gym's news also comes by SMS. */
export function NotificationSettings({
  slug,
  campaignSms,
  publicKey,
}: {
  slug: string;
  campaignSms: boolean;
  /** Empty when this server has no push keys. */
  publicKey: string;
}) {
  const confirm = useConfirm();
  const [push, setPush] = useState<PushState | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();

  useEffect(() => {
    if (!publicKey) return;
    readPushState().then(
      ({ state }) => setPush(state),
      () => setPush("unsupported"),
    );
  }, [publicKey]);

  function turnOn() {
    startTransition(async () => {
      setProblem(null);
      if ((await Notification.requestPermission()) !== "granted") {
        setPush("blocked");
        return;
      }
      const registration = await navigator.serviceWorker.ready;
      const subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: keyBytes(publicKey),
      });
      const json = subscription.toJSON();
      const result = await savePushSubscription(slug, {
        endpoint: subscription.endpoint,
        keys: { p256dh: json.keys?.p256dh ?? "", auth: json.keys?.auth ?? "" },
      });
      if (!result.ok) {
        await subscription.unsubscribe();
        setProblem(result.problem);
        return;
      }
      setPush("on");
    });
  }

  async function turnOff() {
    const ok = await confirm({
      title: "Turn off notifications on this device?",
      body: "They still reach your inbox here, and any other device where they're on.",
      confirmLabel: "Turn off",
    });
    if (!ok) return;
    startTransition(async () => {
      const { subscription } = await readPushState();
      if (subscription) {
        await forgetPushSubscription(slug, subscription.endpoint);
        await subscription.unsubscribe();
      }
      setPush("off");
    });
  }

  function toggleSms(on: boolean) {
    startTransition(async () => {
      const result = await setCampaignSms(slug, on);
      setProblem(result.ok ? null : result.problem);
    });
  }

  return (
    <Card
      role="region"
      aria-label="How you get notifications"
      className="flex min-w-0 flex-[1_1_300px] flex-col gap-5 p-6"
    >
      <h2 className="m-0 display text-[20px]">How you get them</h2>
      {publicKey && push && (
        <div className="flex flex-col gap-3">
          <p className="m-0 text-sm leading-relaxed text-ink-soft">{PUSH_TEXT[push]}</p>
          {push === "off" && (
            <Button onClick={turnOn} disabled={pending} className="self-start">
              Turn on notifications
            </Button>
          )}
          {push === "on" && (
            <Button variant="ghost" onClick={turnOff} disabled={pending} className="self-start">
              Turn off on this device
            </Button>
          )}
        </div>
      )}
      <label className="flex items-start gap-3 text-sm">
        <input
          type="checkbox"
          defaultChecked={campaignSms}
          disabled={pending}
          onChange={(e) => toggleSms(e.target.checked)}
          className="mt-0.5 size-4 accent-lime"
        />
        <span>
          <span className="font-semibold">Gym news by SMS.</span>{" "}
          <span className="text-ink-soft">
            Offers and announcements. Receipts and the reminder the day before your plan ends come
            by SMS either way.
          </span>
        </span>
      </label>
      {problem && <ProblemNotice problem={problem} />}
    </Card>
  );
}
