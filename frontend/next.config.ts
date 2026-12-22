import type { NextConfig } from "next";

const BACKEND_URL = process.env.BACKEND_INTERNAL_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  // Allow the dev server's HMR/client resources to be requested from these hosts. Without
  // 127.0.0.1 here, opening the app at http://127.0.0.1:3000 (instead of localhost) makes
  // Next 16 block /_next/webpack-hmr and dev chunks as cross-origin, so the client bundle
  // never hydrates and every page hangs on "Loading…". Dev-only; ignored in production.
  allowedDevOrigins: ["localhost", "127.0.0.1"],
  // Proxies API/media calls to the backend server-side, so the browser only ever talks to
  // this app's own origin. Needed for tunneling (VS Code port forwarding, ngrok, etc.) —
  // without it, the browser would need the backend's URL directly and hit CORS, and any
  // tunnel-per-service setup would need two separately-forwarded, CORS-configured ports.
  async rewrites() {
    return [
      { source: "/api/v1/:path*", destination: `${BACKEND_URL}/api/v1/:path*` },
      { source: "/media/:path*", destination: `${BACKEND_URL}/media/:path*` },
    ];
  },
  experimental: {
    // Next's dev-mode rewrite proxy kills any request still running after 30s (its own
    // hardcoded default) and returns a bare 500 "Internal Server Error" — resume batches of
    // 3+ real files easily exceed that (each takes ~10-12s: PDF extraction + an OpenAI call).
    // Raised well above the slowest realistic batch rather than removing the cap entirely.
    proxyTimeout: 300000,
    // The proxy also buffers the request body in memory with a *default 10MB cap*, past which
    // the body is truncated and the upstream request resets (ECONNRESET → bare 500). An HR
    // phone-screening recording (a Teams/Zoom .mp4) is almost always bigger than that, so raise
    // this to match the L1 recording size limit (see MAX_RECORDING_BYTES in the backend). Note:
    // the body is buffered in the Next process's memory, so this is a dev/POC-scale ceiling, not
    // a streaming upload — keep it in step with the backend + frontend size checks.
    proxyClientMaxBodySize: "500mb",
  },
};

export default nextConfig;
