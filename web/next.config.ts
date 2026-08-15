import type { NextConfig } from "next";

const config: NextConfig = {
  reactStrictMode: true,
  // The API is reached server-side only; the browser talks exclusively to this
  // origin, which keeps auth cookies first-party and removes CORS entirely.
  env: {},
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "no-referrer" },
          { key: "X-Frame-Options", value: "DENY" },
        ],
      },
      {
        // Patient imagery must not be cached by the browser or any intermediary.
        source: "/api/proxy/scans/:path*",
        headers: [{ key: "Cache-Control", value: "no-store, private" }],
      },
    ];
  },
};

export default config;
