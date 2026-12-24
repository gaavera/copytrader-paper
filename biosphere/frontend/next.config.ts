import type { NextConfig } from "next";

/** La API se sirve en el mismo origen: así la cookie de sesión es SameSite=Strict. */
const config: NextConfig = {
  output: "standalone",
  async rewrites() {
    const backend = process.env.BIOSPHERE_API_URL ?? "http://localhost:8000";
    return [
      { source: "/api/:path*", destination: `${backend}/api/:path*` },
      { source: "/health", destination: `${backend}/health` },
      { source: "/ready", destination: `${backend}/ready` },
    ];
  },
};

export default config;
