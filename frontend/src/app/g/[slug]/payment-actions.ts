"use server";

import { refresh } from "next/cache";

import { api, type MyPayment, type Payment, type PaymentQuote } from "@/lib/api";
import type { Problem } from "@/lib/problem";

/**
 * Payment actions shared by the member home, the admin People panel and the front desk.
 * `who` is "me" for the signed-in member's own membership, or a subscription id for staff.
 * The API checks roles and prices everything; these only relay and refresh.
 */
export type Payer = "me" | { subscription: string };

type Result<T> = { ok: true; data: T } | { ok: false; problem: Problem };

export type QuoteChoice = { plan?: string | null; period_count: number };

export async function quotePayment(
  slug: string,
  who: Payer,
  choice: QuoteChoice,
): Promise<Result<PaymentQuote>> {
  const client = await api(slug);
  const { data, error } =
    who === "me"
      ? await client.POST("/api/v1/my/payments/quote/", { body: choice })
      : await client.POST("/api/v1/payments/quote/", {
          body: { ...choice, subscription: who.subscription },
        });
  if (error) return { ok: false, problem: error as Problem };
  return { ok: true, data };
}

/** Cash or an M-Pesa code, already received at the desk. `amount_kes` echoes the quote. */
export async function recordPayment(
  slug: string,
  body: {
    subscription: string;
    method: "cash" | "mpesa_code";
    plan?: string | null;
    period_count: number;
    amount_kes: number;
    mpesa_receipt?: string;
  },
): Promise<Result<Payment>> {
  const client = await api(slug);
  const { data, error } = await client.POST("/api/v1/payments/", { body });
  if (error) return { ok: false, problem: error as Problem };
  refresh();
  return { ok: true, data };
}

export async function sendPrompt(
  slug: string,
  who: Payer,
  body: QuoteChoice & { phone_number?: string },
): Promise<Result<Payment | MyPayment>> {
  const client = await api(slug);
  const { data, error } =
    who === "me"
      ? await client.POST("/api/v1/my/payments/mpesa-prompt/", { body })
      : await client.POST("/api/v1/payments/mpesa-prompt/", {
          body: { ...body, phone_number: body.phone_number ?? "", subscription: who.subscription },
        });
  if (error) return { ok: false, problem: error as Problem };
  return { ok: true, data };
}

/** Asks M-Pesa about a pending prompt. Refreshes the page once it has settled. */
export async function checkPayment(
  slug: string,
  who: Payer,
  id: string,
): Promise<Result<Payment | MyPayment>> {
  const client = await api(slug);
  const { data, error } =
    who === "me"
      ? await client.POST("/api/v1/my/payments/{id}/check/", { params: { path: { id } } })
      : await client.POST("/api/v1/payments/{id}/check/", { params: { path: { id } } });
  if (error) return { ok: false, problem: error as Problem };
  if (data.state !== "pending") refresh();
  return { ok: true, data };
}

/** Admins only: undo the latest payment of a membership, with a reason for the log. */
export async function voidPayment(
  slug: string,
  id: string,
  reason: string,
): Promise<{ ok: true } | { ok: false; problem: Problem }> {
  const client = await api(slug);
  const { error } = await client.POST("/api/v1/payments/{id}/transitions/{transition}/", {
    params: { path: { id, transition: "void" } },
    body: { reason },
  });
  if (error) return { ok: false, problem: error as Problem };
  refresh();
  return { ok: true };
}
