import type { NextConfig } from "next";

// Tolerate "https://x.onrender.com/" and "https://x.onrender.com/api" in the env var.
const API_URL = (process.env.API_URL ?? "http://127.0.0.1:8000").replace(/\/+$/, "").replace(/\/api$/, "");

const nextConfig: NextConfig = {
  // Lets a production build run next to `npm run dev` (which locks .next).
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
  // The browser only ever talks to this origin. /api/* is proxied to FastAPI,
  // so the auth cookies FastAPI sets are first-party and httpOnly.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }];
  },
};

export default nextConfig;
