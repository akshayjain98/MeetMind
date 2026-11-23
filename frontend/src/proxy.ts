import { type NextRequest, NextResponse } from "next/server";

import { SESSION_COOKIE } from "@/lib/auth-constants";

/**
 * Optimistic gate only: if there's no session cookie at all, skip rendering the app and go
 * straight to /login. It does NOT validate the cookie; the backend does that on every API call,
 * and <AuthGate> handles expired or forged sessions client-side.
 */
export function proxy(request: NextRequest) {
  if (request.cookies.has(SESSION_COOKIE)) return NextResponse.next();

  const url = request.nextUrl.clone();
  const next = `${request.nextUrl.pathname}${request.nextUrl.search}`;
  url.pathname = "/login";
  url.search = next === "/" ? "" : `?next=${encodeURIComponent(next)}`;
  return NextResponse.redirect(url);
}

export const config = {
  // Everything except the login page, the API proxy, Next internals and static files.
  matcher: ["/((?!login|api|worklets|_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|ico)$).*)"],
};
