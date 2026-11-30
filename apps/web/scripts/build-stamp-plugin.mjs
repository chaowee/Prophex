/**
 * 每次 Vite 构建结束后记录 dist 指纹。
 *
 * 门禁构建、本地按需构建、发布打包都走同一个 `vite build`，因此 stamp 只有一份实现；
 * 源码启动只需要比较 stamp，不必知道构建是由谁触发的。
 */

import path from "node:path";
import { fileURLToPath } from "node:url";

import { recordBuildState } from "./build-state.mjs";

const root = fileURLToPath(new URL("../", import.meta.url));

export function prophexBuildStamp() {
  let distDir = path.join(root, "dist");
  return {
    name: "prophex-build-stamp",
    apply: "build",
    configResolved(config) {
      distDir = path.resolve(config.root, config.build.outDir);
    },
    closeBundle() {
      recordBuildState(root, distDir);
    },
  };
}
