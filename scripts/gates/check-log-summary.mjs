#!/usr/bin/env node
/**
 * 门禁日志摘要器。
 *
 * 存在的理由：`pnpm check` 的日志有 600+ 行、15 段，而"这一轮到底绿没绿"只需要十几行结论。
 * 人（和 AI）从长日志里逐段找结论既费时又容易漏——本仓就发生过"只看退出码，漏掉一段格式化失败"。
 *
 * 设计上只有一条硬要求：**段列表必须从 `package.json` 的 check 脚本解析出来**，
 * 不能在这里复制一份。复制出来的清单会和真实链路漂移，而"防漂移"正是本文件存在的意义。
 * 因此：
 *   - 链段来源 = `package.json` → `scripts.check` 按 `&&` 切分；
 *   - 每段的判定探针按脚本名匹配，匹配不到的段会被明确标成"未知段"而不是默默通过；
 *   - 探针匹配不上的段会打印它自己的原文片段，绝不把"我没看懂"说成"通过"。
 *
 * 用法：
 *   pnpm check:summary                跑完整链路，只打印摘要；有段失败时附上该段原文
 *   pnpm check:summary --log <文件>   只分析一份已保存的日志（不运行门禁）
 *
 * 退出码与 `pnpm check` 一致，因此它可以替代 `pnpm check` 使用。
 */
import { spawnSync } from "node:child_process";
import { mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const CHECK_LOG_RETENTION = 10;
const ANSI = /\[[0-9;]*m/g;
const BANNER = /^> (\S+@\S+) ([^\s]+)(?:\s.*)?$/;

/** 从仓库脚本定义里读链段，避免在本文件里维护第二份清单。 */
function readChain() {
  const pkg = JSON.parse(readFileSync(path.join(repoRoot, "package.json"), "utf8"));
  return pkg.scripts.check
    .split("&&")
    .map((segment) => segment.trim())
    .filter(Boolean)
    .map((segment) => {
      const tokens = segment.split(/\s+/);
      return { segment, script: tokens[tokens.length - 1] };
    });
}

function runCheck() {
  // Windows 上 `corepack` 是个 .cmd，必须经 shell 才找得到；但走 shell 时命令要**整条一个字符串**——
  // 传 args 数组会触发 DEP0190（参数不转义、只做拼接），于是每跑一次门禁都在日志顶上留一条弃用警告。
  const useShell = process.platform === "win32";
  const result = spawnSync(...(useShell ? ["corepack pnpm run check"] : ["corepack", ["pnpm", "run", "check"]]), {
    cwd: repoRoot,
    encoding: "utf8",
    maxBuffer: 64 * 1024 * 1024,
    shell: useShell,
    env: { ...process.env, FORCE_COLOR: "0", NO_COLOR: "1" },
  });
  const raw = `${result.stdout ?? ""}${result.stderr ?? ""}`;
  return { status: result.status ?? 1, log: raw.replace(ANSI, "") };
}

/**
 * 只留最近若干份门禁日志。
 *
 * 每次 `check:summary` 都把整份 600+ 行日志写进 `.runtime/tmp/` 并从不清理——与
 * managed_runtime 清理测试残渣是同一件事的两个现场（一个是 pytest 的临时区，一个是本文件自己写的日志）。留 10 份够用：出问题时会去翻
 * "最近那几次跑到底说了什么"，而不是第 47 次。删不掉不影响判定，所以只当尽力而为。
 */
function pruneCheckLogs(logDir) {
  let candidates;
  try {
    candidates = readdirSync(logDir, { withFileTypes: true }).filter(
      (entry) => entry.isFile() && /^check-.+\.log$/.test(entry.name),
    );
  } catch {
    return;
  }
  const dated = [];
  for (const entry of candidates) {
    const full = path.join(logDir, entry.name);
    try {
      dated.push({ full, mtimeMs: statSync(full).mtimeMs });
    } catch {
      // 刚被别人删掉：正是要的结果。
    }
  }
  dated.sort((a, b) => b.mtimeMs - a.mtimeMs);
  for (const stale of dated.slice(CHECK_LOG_RETENTION)) {
    try {
      rmSync(stale.full, { force: true });
    } catch {
      // 磁盘没清成而已，本次摘要照样有效。
    }
  }
}

/**
 * 把日志按 banner（`> pkg@ver script`）切成小节。
 * `pre*` 钩子（如 prebuild）紧跟其主脚本之前，所以按 banner 名收集时会一并归入该段。
 */
function splitSections(log) {
  const lines = log.split(/\r?\n/);
  const sections = new Map();
  let current = { name: "(启动)", lines: [] };
  const ordered = [current];
  for (const line of lines) {
    const match = BANNER.exec(line);
    if (match) {
      current = { name: match[2], lines: [] };
      ordered.push(current);
      sections.set(match[2], [...(sections.get(match[2]) ?? []), current]);
      continue;
    }
    current.lines.push(line);
  }
  return { ordered, sections };
}

/** 取一段的文本；`pre*` 钩子的输出也算这一段。 */
function sectionText(sections, script) {
  const parts = sections.get(script) ?? [];
  const pre = sections.get(`pre${script}`) ?? [];
  return [...pre, ...parts]
    .map((section) => section.lines.join("\n"))
    .join("\n")
    .trim();
}

/** 失败证据的窄判据：静默门禁段只在无正文回显且无错误标志时算通过。 */
const isError = (text) => /^Error: /m.test(text) || /check failed/i.test(text);
const hasNoBodyOutput = (text) =>
  !isError(text) &&
  text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line !== "" && !line.startsWith("> ")).length === 0;

/** 每段的"看什么"。返回 ok=false 时调用方会打印该段原文，不会替它下结论。 */
export const PROBES = {
  "security:exceptions": (text) => ({
    ok: hasNoBodyOutput(text),
    summary: hasNoBodyOutput(text) ? "通过（无输出）" : "见原文",
  }),
  maintainability: (text) => ({
    ok: /Maintainability check passed/.test(text),
    summary: /Maintainability check passed/.test(text) ? "通过" : "见原文",
  }),
  "dependencies:consistency": (text) => ({
    ok: hasNoBodyOutput(text),
    summary: hasNoBodyOutput(text) ? "通过（无输出）" : "见原文",
  }),
  "gate:contract": (text) => {
    const pass = /pass (\d+)/.exec(text)?.[1];
    const fail = /fail (\d+)/.exec(text)?.[1];
    return { ok: fail === "0" && Boolean(pass), summary: `pass ${pass ?? "?"} / fail ${fail ?? "?"}` };
  },
  "gateway:lint": (text) => ({
    ok: /All checks passed!/.test(text),
    summary: /All checks passed!/.test(text) ? "All checks passed" : "见原文",
  }),
  "gateway:typecheck": (text) => {
    const files = /no issues found in (\d+) source files/.exec(text)?.[1];
    return { ok: Boolean(files), summary: files ? `${files} 文件 0 错误` : "见原文" };
  },
  "gateway:test": (text) => {
    const passed = /(\d+) passed/.exec(text)?.[1];
    const deselected = /(\d+) deselected/.exec(text)?.[1];
    const failed = /(\d+) failed/.exec(text)?.[1];
    const errors = /(\d+) errors?/.exec(text)?.[1];
    return {
      ok: Boolean(passed) && (failed === undefined || failed === "0") && (errors === undefined || errors === "0"),
      summary: passed
        ? `${passed} 通过${deselected ? ` / ${deselected} deselected` : ""}${failed ? ` / ${failed} 失败` : ""}${errors ? ` / ${errors} 错误` : ""}`
        : "见原文",
    };
  },
  typecheck: (text) => ({
    ok: !/error TS\d+/.test(text) && !isError(text),
    summary: /error TS\d+/.test(text) || isError(text) ? "有 TS 错误，见原文" : "通过",
  }),
  lint: (text) => {
    const match = /(\d+) problems? \((\d+) errors?, (\d+) warnings?\)/.exec(text);
    if (match) {
      return { ok: match[2] === "0" && match[3] === "0", summary: `${match[2]} errors / ${match[3]} warnings` };
    }
    const body = text
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter((line) => line !== "" && !line.startsWith("> "));
    const clean = body.length === 0 && !isError(text);
    return { ok: clean, summary: clean ? "0 errors / 0 warnings" : "见原文" };
  },
  test: (text) => {
    const files = /Test Files\s+(.*)$/m.exec(text)?.[1]?.trim();
    const tests = /Tests\s+(.*)$/m.exec(text)?.[1]?.trim();
    return {
      // 两行都要判：只判 `Test Files` 时，`Tests 3 failed | 514 passed` 也会算通过。
      ok: Boolean(files) && !/failed/i.test(files) && !/failed/i.test(tests ?? ""),
      summary: files ? `${files} 文件 · ${tests ?? "?"} 用例` : "见原文",
    };
  },
  build: (text) => {
    const built = /built in ([\d.]+s)/.exec(text)?.[1];
    const css = /Structural color budget: (\d+)\/(\d+)/.exec(text);
    const ts = /Source raw color budget: (\d+)\/(\d+)/.exec(text);
    return {
      ok: Boolean(built),
      summary: built
        ? `${built} · 写死色 CSS ${css?.[1] ?? "?"}/${css?.[2] ?? "?"} · TS ${ts?.[1] ?? "?"}/${ts?.[2] ?? "?"}`
        : "见原文",
    };
  },
  "check:typography": (text) => ({
    ok: /Typography check passed/.test(text),
    summary: /Typography check passed/.test(text) ? "通过" : "见原文",
  }),
  "styles:test": (text) => {
    const pass = /pass (\d+)/.exec(text)?.[1];
    const fail = /fail (\d+)/.exec(text)?.[1];
    return { ok: fail === "0" && Boolean(pass), summary: `pass ${pass ?? "?"} / fail ${fail ?? "?"}` };
  },
  "format:check": (text) => ({
    ok: /All matched files use Prettier code style!/.test(text),
    summary: /All matched files use Prettier code style!/.test(text) ? "Prettier 干净" : "见原文",
  }),
  "gateway:format:check": (text) => {
    // ruff 不干净时打的是 `2 files would be reformatted, 217 files already formatted`——
    // 失败行里**同时含**成功短语，所以只看 "already formatted" 会把失败的段判成通过：
    // `pnpm check` 退 1，而这张表照样印「217 文件已格式化」，且它正是文档让人代替读日志的那张表。
    // 先判"待重排"的个数，再认成功。
    const dirty = /(\d+) files? would be reformatted/.exec(text)?.[1];
    if (dirty !== undefined) {
      return { ok: false, summary: `${dirty} 个文件待 ruff format` };
    }
    const formatted = /(\d+) files already formatted/.exec(text)?.[1];
    return { ok: Boolean(formatted), summary: formatted ? `${formatted} 文件已格式化` : "见原文" };
  },
};

function main() {
  const chain = readChain();
  const logFlag = process.argv.indexOf("--log");
  const providedLog = logFlag >= 0 ? process.argv[logFlag + 1] : null;

  let log;
  let logPath;
  let exitCode;
  if (providedLog) {
    logPath = path.resolve(repoRoot, providedLog);
    log = readFileSync(logPath, "utf8").replace(ANSI, "");
  } else {
    const result = runCheck();
    log = result.log;
    exitCode = result.status;
    const logDir = path.join(repoRoot, ".runtime", "tmp");
    mkdirSync(logDir, { recursive: true });
    logPath = path.join(logDir, `check-${new Date().toISOString().replace(/[:.]/g, "-")}.log`);
    writeFileSync(logPath, log, "utf8");
    pruneCheckLogs(logDir);
  }

  const { sections } = splitSections(log);
  const rows = [];
  const failures = [];
  for (const [index, stage] of chain.entries()) {
    const probe = PROBES[stage.script];
    // 段落不存在 ≠ "它跑出来什么都没有 ⇒ 通过"：那正是本文件开头禁止的那类误判。
    // 两段静默脚本（`security:exceptions` / `dependencies:consistency`）的判据就是"无输出即通过"，
    // 于是日志被截断、或该段压根没跑时，它们会跟着一起报"通过"。
    if (!sections.has(stage.script) && !sections.has(`pre${stage.script}`)) {
      rows.push([String(index + 1).padStart(2), stage.script.padEnd(24), "日志里没有这一段（未运行或被截断）"]);
      failures.push({ label: stage.script, text: "" });
      continue;
    }
    const text = sectionText(sections, stage.script);
    if (!probe) {
      rows.push([String(index + 1).padStart(2), stage.script.padEnd(24), "未知段（请给摘要器补探针）"]);
      failures.push({ label: stage.script, text });
      continue;
    }
    const { ok, summary } = probe(text);
    rows.push([String(index + 1).padStart(2), stage.script.padEnd(24), summary]);
    if (!ok) failures.push({ label: stage.script, text });
  }

  const source = providedLog ? `分析已有日志 ${logPath}（未运行门禁）` : `完整日志：${logPath}`;
  console.log(`\n门禁摘要（${chain.length} 段；${source}）\n`);
  for (const row of rows) console.log(`  ${row[0]}  ${row[1]}  ${row[2]}`);

  if (failures.length === 0) {
    console.log(`\n${chain.length}/${chain.length} 段命中预期判定。\n`);
  } else {
    console.log(`\n有 ${failures.length} 段没有命中预期判定，原文如下：\n`);
    for (const failure of failures) {
      console.log(`──── ${failure.label} ────`);
      console.log(failure.text.split("\n").slice(-40).join("\n"));
      console.log("");
    }
  }
  if (providedLog) {
    process.exitCode = failures.length === 0 ? 0 : 1;
  } else {
    // 门禁结论以逐段日志探针为准，不单独信任子进程退出码。
    process.exitCode = exitCode === 0 && failures.length === 0 ? 0 : 1;
  }
}

// 被 import 时不许跑链：`scripts/gate-contract.node-test.mjs` 只取 `PROBES` 判探针本身。
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main();
}
