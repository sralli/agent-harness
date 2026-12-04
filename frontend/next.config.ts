import type { NextConfig } from "next";

// The browser talks to this origin only; Next forwards the API routes to the backend.
const api = process.env.HARNESS_API_URL ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  async rewrites() {
    return ["auth", "agui", "agents", "runs", "artifacts"].map((p) => ({ source: `/${p}/:path*`, destination: `${api}/${p}/:path*` }));
  },
};

export default config;
