import { readFileSync } from "node:fs";

/** @type {import('next').NextConfig} */

// Both Electron and Docker builds use Next's 'standalone' output so Electron
// spawns a self-contained Node server and Docker runs `node server.js` directly
// as PID 1 without shipping devDependencies or wrapping in `npm run start`.

// Settings > Software Version showed "dev" everywhere except inside the Electron
// window (which asks the main process). Bake the package version into the build.
const packageVersion = JSON.parse(
  readFileSync(new URL("./package.json", import.meta.url), "utf-8"),
).version;

const nextConfig = {
  output: "standalone",
  reactStrictMode: true,
  serverExternalPackages: ["esbuild"],
  outputFileTracingExcludes: {
    "*": [
      "./dist/installers/**",
      "./dist/electron/**",
      "./dist/maintenance/**",
      "./playwright-report/**",
      "./test-results/**",
      "./.git/**",
    ],
  },
  outputFileTracingIncludes: {
    "*": [
      "./node_modules/next/dist/compiled/next-server/*.runtime.prod.js",
    ],
  },
  env: {
    NEXT_PUBLIC_APP_VERSION: process.env.NEXT_PUBLIC_APP_VERSION || packageVersion,
  },
  poweredByHeader: false,
  images: {
    unoptimized: true,
  },
  async headers() {
    return [
      {
        source: "/((?!api/local/preview/).*)",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
        ],
      },
    ];
  },
};

export default nextConfig;
