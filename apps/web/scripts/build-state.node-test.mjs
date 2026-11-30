import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";

import { BUILD_STAMP_FILE, buildFreshness, recordBuildState } from "./build-state.mjs";

function makeRoot({ streamPath = true } = {}) {
  const root = mkdtempSync(path.join(os.tmpdir(), "prophex-build-state-"));
  mkdirSync(path.join(root, "src"), { recursive: true });
  mkdirSync(path.join(root, "public"), { recursive: true });
  mkdirSync(path.join(root, "dist", "assets"), { recursive: true });
  writeFileSync(path.join(root, "src", "main.ts"), "export const value = 1;\n");
  writeFileSync(path.join(root, "src", "main.test.ts"), "test only\n");
  writeFileSync(path.join(root, "public", "logo.svg"), "<svg>v1</svg>\n");
  writeFileSync(path.join(root, "index.html"), "<html><body></body></html>\n");
  writeFileSync(path.join(root, "package.json"), JSON.stringify({ version: "0.1.0" }));
  writeFileSync(path.join(root, "dist", "index.html"), "<html></html>\n");
  writeFileSync(path.join(root, "dist", "favicon.svg"), "<svg></svg>\n");
  writeFileSync(
    path.join(root, "dist", "assets", "app.js"),
    streamPath ? "const path = '/api/v1/market/stream';\n" : "const path = '/api/v1/health';\n",
  );
  return root;
}

test("records a fresh build and invalidates it on source, dist, or version changes", (t) => {
  const root = makeRoot();
  t.after(() => rmSync(root, { recursive: true, force: true }));

  recordBuildState(root, path.join(root, "dist"));
  assert.equal(buildFreshness(root, path.join(root, "dist")).fresh, true);

  writeFileSync(path.join(root, "src", "main.ts"), "export const value = 2;\n");
  assert.equal(buildFreshness(root, path.join(root, "dist")).fresh, false);

  recordBuildState(root, path.join(root, "dist"));
  writeFileSync(path.join(root, "public", "logo.svg"), "<svg>v2</svg>\n");
  assert.equal(buildFreshness(root, path.join(root, "dist")).fresh, false);

  recordBuildState(root, path.join(root, "dist"));
  writeFileSync(path.join(root, ".env.local"), "VITE_CUSTOM=1\n");
  assert.equal(buildFreshness(root, path.join(root, "dist")).fresh, false);

  recordBuildState(root, path.join(root, "dist"));
  writeFileSync(path.join(root, "dist", "favicon.svg"), "<svg>tampered</svg>\n");
  assert.equal(buildFreshness(root, path.join(root, "dist")).fresh, false);

  recordBuildState(root, path.join(root, "dist"));
  rmSync(path.join(root, "dist", BUILD_STAMP_FILE));
  assert.equal(buildFreshness(root, path.join(root, "dist")).fresh, false);
});

test("test-only changes do not invalidate the production build", (t) => {
  const root = makeRoot();
  t.after(() => rmSync(root, { recursive: true, force: true }));

  recordBuildState(root, path.join(root, "dist"));
  writeFileSync(path.join(root, "src", "main.test.ts"), "changed test only\n");
  assert.equal(buildFreshness(root, path.join(root, "dist")).fresh, true);
});

test("refuses to record a build that lost the market stream path", (t) => {
  const root = makeRoot({ streamPath: false });
  t.after(() => rmSync(root, { recursive: true, force: true }));

  assert.throws(() => recordBuildState(root, path.join(root, "dist")), /missing \/api\/v1\/market\/stream/);
});
