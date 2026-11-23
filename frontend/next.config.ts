import type { NextConfig } from "next";

// Server-side only (no NEXT_PUBLIC_ prefix): never shipped to the browser.
const BACKEND_URL = process.env.MEETMIND_BACKEND_URL ?? "http://127.0.0.1:8000";

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "same-origin" },
  // Mic + tab capture are needed from Milestone 6; nothing else is.
  {
    key: "Permissions-Policy",
    value: "microphone=(self), display-capture=(self), camera=(), geolocation=()",
  },
];

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  poweredByHeader: false,
  experimental: {
    // When proxy.ts is active Next buffers request bodies, by default only up to 10 MB, and
    // silently truncates the rest. Uploads are capped at 20 MB by the backend; leave headroom
    // for multipart framing. (Our proxy matcher skips /api, but this keeps that from mattering.)
    proxyClientMaxBodySize: "25mb",
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    // The browser only talks to this origin: the session cookie stays first-party and
    // SameSite=Strict, and no CORS is involved. The backend still enforces Origin and Host.
    return [{ source: "/api/:path*", destination: `${BACKEND_URL}/api/:path*` }];
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
