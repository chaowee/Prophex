import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const policyPath = path.join(repoRoot, "scripts", "gates", "security-exceptions.json");
const DATE = /^\d{4}-\d{2}-\d{2}$/;

/**
 * 校验安全例外台账（不是 CVE 扫描）。
 *
 * 空台账是合法状态：它说的是“没有需要登记的例外”，不是“扫过了没问题”。真正的依赖审计
 * 需要联网工具，留在链外；这一段只保证每条例外都有负责人、理由和到期日，且过期会红。
 */
export function validateSecurityPolicy(policy, today = new Date().toISOString().slice(0, 10)) {
  if (policy?.schemaVersion !== 1) {
    throw new Error("Security exceptions policy schemaVersion must be 1.");
  }
  if (!Array.isArray(policy.exceptions)) {
    throw new Error("Security exceptions policy requires an exceptions array.");
  }
  for (const exception of policy.exceptions) {
    if (typeof exception?.id !== "string" || !exception.id.trim()) {
      throw new Error("Security exceptions require a non-empty id.");
    }
    if (typeof exception.owner !== "string" || !exception.owner.trim()) {
      throw new Error(`Security exception ${exception.id} requires an owner.`);
    }
    if (typeof exception.reason !== "string" || !exception.reason.trim()) {
      throw new Error(`Security exception ${exception.id} requires a reason.`);
    }
    if (typeof exception.expiresOn !== "string" || !DATE.test(exception.expiresOn)) {
      throw new Error(`Security exception ${exception.id} requires an ISO expiresOn date.`);
    }
    if (exception.expiresOn < today) {
      throw new Error(`Security exception ${exception.id} expired on ${exception.expiresOn}.`);
    }
  }
  return policy.exceptions.length;
}

function main() {
  const policy = JSON.parse(fs.readFileSync(policyPath, "utf8"));
  // 成功不输出：门禁第 1 段的约定是“无输出即通过”。
  validateSecurityPolicy(policy);
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  main();
}
