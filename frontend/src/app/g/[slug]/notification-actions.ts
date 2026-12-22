"use server";

import { refresh } from "next/cache";

import { api } from "@/lib/api";
import type { Problem } from "@/lib/problem";

/** Inbox, push and SMS-preference actions for the signed-in person. The API checks it's theirs. */
type Result<T> = { ok: true; data: T } | { ok: false; problem: Problem };

function done<T>(data: T | undefined, error: unknown, { reload = true } = {}): Result<T> {
  if (error || data === undefined) return { ok: false, problem: error as Problem };
  if (reload) refresh();
  return { ok: true, data };
}

export async function markRead(slug: string, id: string) {
  const client = await api(slug);
  const { data, error } = await client.POST("/api/v1/my/notifications/{id}/read/", {
    params: { path: { id } },
  });
  return done(data, error);
}

export async function markAllRead(slug: string) {
  const client = await api(slug);
  const { data, error } = await client.POST("/api/v1/my/notifications/read-all/");
  return done(data, error);
}

/** Saves this browser's push subscription, so notifications reach it. */
export async function savePushSubscription(
  slug: string,
  subscription: { endpoint: string; keys: { p256dh: string; auth: string } },
) {
  const client = await api(slug);
  const { data, error } = await client.POST("/api/v1/my/push-subscriptions/", {
    body: subscription,
  });
  return done(data, error, { reload: false });
}

export async function forgetPushSubscription(slug: string, endpoint: string) {
  const client = await api(slug);
  const { error, response } = await client.POST("/api/v1/my/push-subscriptions/forget/", {
    body: { endpoint },
  });
  return done(error ? undefined : response.status, error, { reload: false });
}

export async function setCampaignSms(slug: string, on: boolean) {
  const client = await api(slug);
  const { data, error } = await client.PATCH("/api/v1/my/notification-settings/", {
    body: { campaign_sms: on },
  });
  return done(data, error);
}
