/**
 * 界面双语完整性的门禁用例：把 `check-i18n-completeness.mjs` 的检查
 * 挂进 `gate:contract`——生产源码里"没有双语出口的中文字面量"必须为 0。
 * 扫描规则与白名单住在扫描器本体；这里只负责在门禁里跑它并断言退出码。
 */
import { execFileSync } from "node:child_process";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));

test("every Chinese literal in production sources has a bilingual outlet", () => {
  const scanner = path.join(here, "check-i18n-completeness.mjs");
  // 扫描器违规时以非零码退出并把清单打到 stderr；execFileSync 让失败在这里现形。
  execFileSync(process.execPath, [scanner], { encoding: "utf8" });
});
