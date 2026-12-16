import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  async rewrites() {
    const proxyTarget = process.env.API_PROXY_TARGET?.trim();
    if (!proxyTarget) {
      return [];
    }
    const cleanTarget = proxyTarget.replace(/\/+$/, "");
    return [
      {
        source: "/api/v1/:path*",
        destination: `${cleanTarget}/:path*`,
      },
    ];
  },
};

export default nextConfig;
