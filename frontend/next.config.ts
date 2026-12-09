import type { NextConfig } from "next";

const nextConfiguration: NextConfig = {
  /* configuration options here */
  cacheComponents: true,
  partialPrefetching: true,
  experimental: {
    // Each backend model request waits up to 120 seconds and may retry once; the proxy must cover that wait.
    proxyTimeout: 300_000,
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },

  rewrites: async () => {
    return [
      {
        source: "/backend/:path*",
        destination: `${process.env.FASTAPI_BASE_URL}/:path*`
      }
    ];
  }
};

export default nextConfiguration;
