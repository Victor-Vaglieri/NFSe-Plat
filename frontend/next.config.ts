import type { NextConfig } from "next";
import { buildNextRewrites } from "./src/lib/config.ts";

const nextConfig: NextConfig = {
  async rewrites() {
    return buildNextRewrites(process.env.BACKEND_PROXY_TARGET);
  },
};

export default nextConfig;
