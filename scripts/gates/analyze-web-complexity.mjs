import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const BRANCH_LIMIT = 35;
const HOOK_LINE_LIMIT = 200;

function isFunctionNode(ts, node) {
  return (
    ts.isFunctionDeclaration(node) ||
    ts.isFunctionExpression(node) ||
    ts.isArrowFunction(node) ||
    ts.isMethodDeclaration(node) ||
    ts.isGetAccessorDeclaration(node) ||
    ts.isSetAccessorDeclaration(node) ||
    ts.isConstructorDeclaration(node)
  );
}

function nameFromDeclaration(ts, node, parent) {
  if (node.name && ts.isIdentifier(node.name)) return node.name.text;
  if (node.name && (ts.isStringLiteral(node.name) || ts.isNumericLiteral(node.name))) {
    return node.name.text;
  }
  if (parent && ts.isVariableDeclaration(parent) && ts.isIdentifier(parent.name)) {
    return parent.name.text;
  }
  if (
    parent &&
    (ts.isPropertyAssignment(parent) || ts.isPropertyDeclaration(parent)) &&
    (ts.isIdentifier(parent.name) || ts.isStringLiteral(parent.name))
  ) {
    return parent.name.text;
  }
  return null;
}

function countBranches(ts, root) {
  let total = 1;
  const visit = (node) => {
    if (node !== root && isFunctionNode(ts, node)) return;
    if (
      ts.isIfStatement(node) ||
      ts.isForStatement(node) ||
      ts.isForInStatement(node) ||
      ts.isForOfStatement(node) ||
      ts.isWhileStatement(node) ||
      ts.isDoStatement(node) ||
      ts.isTryStatement(node) ||
      ts.isConditionalExpression(node) ||
      ts.isSwitchStatement(node) ||
      ts.isCaseClause(node) ||
      ts.isDefaultClause(node)
    ) {
      total += 1;
    } else if (ts.isBinaryExpression(node)) {
      const kind = node.operatorToken.kind;
      if (
        kind === ts.SyntaxKind.AmpersandAmpersandToken ||
        kind === ts.SyntaxKind.BarBarToken ||
        kind === ts.SyntaxKind.QuestionQuestionToken ||
        kind === ts.SyntaxKind.AmpersandAmpersandEqualsToken ||
        kind === ts.SyntaxKind.BarBarEqualsToken ||
        kind === ts.SyntaxKind.QuestionQuestionEqualsToken
      ) {
        total += 1;
      }
    }
    ts.forEachChild(node, visit);
  };
  ts.forEachChild(root, visit);
  return total;
}

function isTestFile(rel) {
  return (
    /\.(?:test|spec)\.(?:ts|tsx)$/.test(rel) ||
    /(?:^|\/)[^/]*-(?:test-helper|test-harness|test-utils|test-fixture|test-wrapper)\.(?:ts|tsx)$/.test(rel) ||
    rel.startsWith("apps/web/src/ui/testing/") ||
    rel === "apps/web/src/test-setup.ts"
  );
}

function walk(directory) {
  return fs.readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    const resolved = path.join(directory, entry.name);
    return entry.isDirectory() ? walk(resolved) : [resolved];
  });
}

export function analyzeWebComplexity(repoRootInput) {
  const repoRoot = path.resolve(repoRootInput);
  const require = createRequire(path.join(repoRoot, "apps", "web", "package.json"));
  const ts = require("typescript");
  const root = path.join(repoRoot, "apps", "web", "src");
  const offenders = [];
  const hookOffenders = [];
  const files = walk(root)
    .map((file) => path.relative(repoRoot, file).replaceAll(path.sep, "/"))
    .filter((rel) => /\.(?:ts|tsx)$/.test(rel) && !isTestFile(rel))
    .sort();

  for (const rel of files) {
    const filePath = path.join(repoRoot, ...rel.split("/"));
    const source = fs.readFileSync(filePath, "utf8");
    const sourceFile = ts.createSourceFile(
      filePath,
      source,
      ts.ScriptTarget.Latest,
      true,
      rel.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS,
    );
    const visit = (node, parent) => {
      if (isFunctionNode(ts, node)) {
        const name =
          nameFromDeclaration(ts, node, parent) ??
          `<anonymous@${sourceFile.getLineAndCharacterOfPosition(node.getStart(sourceFile)).line + 1}>`;
        const start = sourceFile.getLineAndCharacterOfPosition(node.getStart(sourceFile)).line + 1;
        const end = sourceFile.getLineAndCharacterOfPosition(node.getEnd()).line + 1;
        const lines = end - start + 1;
        const branches = countBranches(ts, node);
        if (branches > BRANCH_LIMIT) {
          offenders.push({ file: rel, name, line: start, lines, branches });
        }
        if (/^use[A-Z0-9]/.test(name) && lines > HOOK_LINE_LIMIT) {
          hookOffenders.push({ file: rel, name, line: start, lines, branches });
        }
      }
      ts.forEachChild(node, (child) => visit(child, node));
    };
    visit(sourceFile, null);
  }
  const compareText = (left, right) => (left < right ? -1 : left > right ? 1 : 0);
  offenders.sort((a, b) => compareText(a.file, b.file) || compareText(a.name, b.name));
  hookOffenders.sort((a, b) => compareText(a.file, b.file) || compareText(a.name, b.name));
  return { offenders, hookOffenders };
}
