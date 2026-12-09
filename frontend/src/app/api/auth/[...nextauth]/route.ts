import type { NextRequest } from "next/server";

import { handlers } from "@/auth";

export const { POST } = handlers;

/** Same as Auth.js's GET, except `/session` never returns tokens to the browser. */
export async function GET(request: NextRequest) {
  const response = await handlers.GET(request);
  if (!request.nextUrl.pathname.endsWith("/session") || !response.ok) return response;

  const session = await response.json();
  if (session) {
    delete session.accessToken;
    delete session.idToken;
  }
  const headers = new Headers(response.headers);
  headers.delete("content-length");
  return Response.json(session, { status: response.status, headers });
}
