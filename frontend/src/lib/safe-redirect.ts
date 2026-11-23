/**
 * Validate a post-login `next` target. Only same-origin relative paths are allowed, which
 * prevents open redirects like `?next=//evil.com` or `?next=https://evil.com`.
 */
export function safeNextPath(raw: string | null | undefined, fallback = "/"): string {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.includes("\\")) {
    return fallback;
  }
  const base = "http://meetmind.invalid";
  let url: URL;
  try {
    url = new URL(raw, base);
  } catch {
    return fallback;
  }
  if (url.origin !== base || url.pathname === "/login") return fallback;
  return `${url.pathname}${url.search}${url.hash}`;
}
