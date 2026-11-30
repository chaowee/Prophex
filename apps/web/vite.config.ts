/// <reference types="vitest" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath, URL } from "node:url";

import { prophexBuildStamp } from "./scripts/build-stamp-plugin.mjs";

function normalizeOrigin(origin: string): string {
  return origin.replace(/\/+$/, "");
}

export default defineConfig(() => {
  const gatewayOrigin = normalizeOrigin(process.env.VITE_PROPHEX_GATEWAY_ORIGIN || "http://127.0.0.1:18432");
  const gatewayProxy = {
    "/api": {
      target: gatewayOrigin,
      changeOrigin: true,
      ws: true,
    },
    "/health": {
      target: gatewayOrigin,
      changeOrigin: true,
    },
  };

  return {
    plugins: [react(), prophexBuildStamp()],
    resolve: {
      alias: {
        "@": fileURLToPath(new URL("./src", import.meta.url)),
      },
    },
    server: {
      port: 5174,
      strictPort: true,
      proxy: gatewayProxy,
    },
    build: {
      rollupOptions: {
        output: {
          manualChunks(id) {
            if (id.includes("/ui/lib/i18n/en-copy/") || id.includes("\\ui\\lib\\i18n\\en-copy\\")) {
              return "en-copy";
            }
            if (!id.includes("node_modules")) return undefined;
            if (id.includes("klinecharts")) return "charts";
            if (id.includes("@radix-ui")) return "radix";
            if (id.includes("lucide-react")) return "icons";
            if (
              id.includes("react-markdown") ||
              id.includes("remark-") ||
              id.includes("micromark") ||
              id.includes("mdast-") ||
              id.includes("hast-") ||
              id.includes("unified") ||
              id.includes("unist-") ||
              id.includes("vfile") ||
              id.includes("property-information") ||
              id.includes("character-entities") ||
              id.includes("decode-named-character-reference")
            ) {
              return "markdown";
            }
            if (
              id.includes("/node_modules/react/") ||
              id.includes("\\node_modules\\react\\") ||
              id.includes("/node_modules/react-dom/") ||
              id.includes("\\node_modules\\react-dom\\") ||
              id.includes("/node_modules/scheduler/") ||
              id.includes("\\node_modules\\scheduler\\")
            ) {
              return "react-vendor";
            }
            return undefined;
          },
        },
      },
    },
    test: {
      environment: "jsdom",
      globals: true,
      setupFiles: ["./src/test-setup.ts"],
    },
  };
});
