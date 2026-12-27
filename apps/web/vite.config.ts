/// <reference types="vitest" />
import fs from "node:fs";
import path from "node:path";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath, URL } from "node:url";

function assertMarketStreamPath(): Plugin {
  let outDir = "dist";
  return {
    name: "prophex-assert-market-stream",
    apply: "build",
    configResolved(config) {
      outDir = path.resolve(config.root, config.build.outDir);
    },
    closeBundle() {
      const assetsDir = path.join(outDir, "assets");
      const bundles = fs.existsSync(assetsDir) ? fs.readdirSync(assetsDir).filter((name) => name.endsWith(".js")) : [];
      const found = bundles.some((name) =>
        fs.readFileSync(path.join(assetsDir, name), "utf8").includes("/api/v1/market/stream"),
      );
      if (!found) {
        throw new Error(
          "Web build is missing /api/v1/market/stream; the runtime token lookup must not be a build-time constant.",
        );
      }
    },
  };
}

function assertStylesheetIntegrity(): Plugin {
  let outDir = "dist";
  return {
    name: "prophex-assert-stylesheet-integrity",
    apply: "build",
    configResolved(config) {
      outDir = path.resolve(config.root, config.build.outDir);
    },
    closeBundle() {
      const assetsDir = path.join(outDir, "assets");
      const bundles = fs.existsSync(assetsDir) ? fs.readdirSync(assetsDir).filter((name) => name.endsWith(".css")) : [];
      if (bundles.length === 0) {
        throw new Error("Web build emitted no stylesheet.");
      }
      const css = bundles.map((name) => fs.readFileSync(path.join(assetsDir, name), "utf8")).join("\n");
      for (const marker of [
        ":root,:host{",
        ":root{--brand-50:",
        ".app-shell{",
        ".type-body-xs{",
        "text-size-adjust:100%",
      ]) {
        if (!css.includes(marker)) {
          throw new Error(`Web stylesheet is missing ${marker}; check Tailwind CSS pipeline and @import ordering.`);
        }
      }
      for (const directive of ["@import", "@tailwind", "@apply", "@config", "@utility"]) {
        if (css.includes(directive)) {
          throw new Error(`Web stylesheet still contains unprocessed ${directive}.`);
        }
      }
    },
  };
}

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
    plugins: [react(), assertMarketStreamPath(), assertStylesheetIntegrity()],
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
    test: (() => {
      const jsdomTsTests = [
        "src/ui/lib/runtime-config.test.ts",
        "src/ui/lib/export-save.test.ts",
        "src/ui/lib/ui-preferences-store.test.ts",
        "src/ui/pages/research/research-export.test.ts",
        "src/ui/pages/research/use-research-sync-job.test.ts",
        "src/ui/pages/workspace/report-export.test.ts",
        "src/ui/pages/workspace/report-print.test.ts",
        "src/ui/pages/workspace/use-analysis-facts.test.ts",
        "src/ui/pages/workspace/use-chart-gap-heal.test.ts",
        "src/ui/domains/chat/chat-attachment-client.test.ts",
        "src/ui/domains/chat/chat-client.test.ts",
        "src/ui/pages/workspace/chat/chat-scroll-memory.test.ts",
        "src/ui/pages/workspace/chat/use-chat-drafts.test.ts",
        "src/ui/pages/workspace/chat/use-chat-tabs.test.ts",
        "src/ui/domains/workspace/chart-panel/chart-anchored-vwap-overlay.test.ts",
        "src/ui/domains/workspace/chart-panel/chart-panel-runtime.test.ts",
        "src/ui/domains/workspace/chart-panel/chart-right-margin.test.ts",
        "src/ui/domains/workspace/chart-panel/chart-selection.test.ts",
        "src/ui/domains/workspace/chart-panel/indicator-cross-language-parity.test.ts",
        "src/ui/domains/workspace/chart-panel/prophex-extra-indicators.test.ts",
        "src/ui/domains/workspace/chart-panel/prophex-modern-indicators.test.ts",
        "src/ui/domains/workspace/chart-panel/use-chart-overlay-sync.test.ts",
        "src/ui/domains/workspace/chart-panel/use-chart-panel-feedback.test.ts",
        "src/ui/domains/workspace/chart-panel/use-chart-stream-liveness.test.ts",
        "src/ui/streams/market-stream-socket.test.ts",
      ];
      return {
        globals: true,
        setupFiles: ["./src/test-setup.ts"],
        projects: [
          {
            extends: true,
            test: {
              name: "node",
              environment: "node",
              include: ["src/**/*.test.ts"],
              exclude: jsdomTsTests,
            },
          },
          {
            extends: true,
            test: {
              name: "jsdom",
              environment: "jsdom",
              include: ["src/**/*.test.tsx", ...jsdomTsTests],
            },
          },
        ],
      };
    })(),
  };
});
