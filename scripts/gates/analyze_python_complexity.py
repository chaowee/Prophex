"""Report backend function complexity using the repository's AST counting rules."""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

BRANCH_LIMIT = 35
LINE_LIMIT = 150
SKIP_DIRS = {"__pycache__"}


def branch_count(node: ast.AST) -> int:
    total = 1
    stack = list(ast.iter_child_nodes(node))
    while stack:
        current = stack.pop()
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef)):
            # Nested functions are reported on their own, not folded into the outer count.
            continue
        if isinstance(current, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.Assert, ast.IfExp)):
            total += 1
        elif isinstance(current, ast.TryStar):
            total += 1
        elif isinstance(current, ast.BoolOp):
            total += len(current.values) - 1
        elif isinstance(current, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            total += sum(len(generator.ifs) for generator in current.generators)
        stack.extend(ast.iter_child_nodes(current))
    return total


def collect_functions(tree: ast.AST, rel: str, prefix: tuple[str, ...] = ()) -> list[dict[str, object]]:
    results: list[dict[str, object]] = []
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if isinstance(node, ast.ClassDef):
                results.extend(collect_functions(node, rel, (*prefix, node.name)))
                continue
            qualname = ".".join((*prefix, node.name))
            lines = (node.end_lineno or node.lineno) - node.lineno + 1
            branches = branch_count(node)
            if branches > BRANCH_LIMIT or lines > LINE_LIMIT:
                results.append(
                    {
                        "file": rel,
                        "name": qualname,
                        "line": node.lineno,
                        "lines": lines,
                        "branches": branches,
                    }
                )
            results.extend(collect_functions(node, rel, (*prefix, node.name)))
        else:
            results.extend(collect_functions(node, rel, prefix))
    return results


LOCK_STORAGE_SCOPE_FILES = (
    "apps/gateway/src/prophex_gateway/services/task/",
    "apps/gateway/src/prophex_gateway/services/infra/event_bus.py",
)

CLOCK_BYPASS_SCOPE = "apps/gateway/src/prophex_gateway/services/"
CLOCK_BYPASS_ALLOWED_FILES = frozenset(
    {"apps/gateway/src/prophex_gateway/services/infra/clock.py"}
)
FORBIDDEN_TIME_MEMBERS = {
    "datetime": frozenset({"now", "utcnow", "today"}),
    "time": frozenset({"time", "monotonic", "sleep", "perf_counter"}),
}
IMPORTED_TIME_CALLS = frozenset({"perf_counter", "sleep", "monotonic", "time"})


def _target_root(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return _target_root(node.value)
    return ""


def collect_clock_bypass_violations(tree: ast.AST, rel: str) -> list[dict[str, object]]:
    if not rel.startswith(CLOCK_BYPASS_SCOPE) or rel in CLOCK_BYPASS_ALLOWED_FILES:
        return []
    imported_time_names: set[str] = set()
    forbidden_aliases: dict[str, frozenset[str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                members = FORBIDDEN_TIME_MEMBERS.get(alias.name)
                if members is not None:
                    forbidden_aliases[alias.asname or alias.name] = members
        elif isinstance(node, ast.ImportFrom):
            if node.module == "time":
                for alias in node.names:
                    if alias.name in IMPORTED_TIME_CALLS:
                        imported_time_names.add(alias.asname or alias.name)
            elif node.module == "datetime":
                for alias in node.names:
                    if alias.name == "datetime":
                        forbidden_aliases[alias.asname or alias.name] = FORBIDDEN_TIME_MEMBERS["datetime"]
                    elif alias.name == "date":
                        forbidden_aliases[alias.asname or alias.name] = frozenset({"today"})
    violations: list[dict[str, object]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        bypassed = False
        if isinstance(func, ast.Attribute):
            root = _target_root(func.value)
            members = forbidden_aliases.get(root, FORBIDDEN_TIME_MEMBERS.get(root))
            bypassed = members is not None and func.attr in members
        elif isinstance(func, ast.Name):
            bypassed = func.id in imported_time_names
        if bypassed:
            violations.append(
                {"file": rel, "line": node.lineno, "call": ast.unparse(node)[:120]}
            )
    return violations


def _is_lock_context(node: ast.AST) -> bool:
    if not isinstance(node, ast.Attribute):
        return False
    attr = node.attr.lower()
    return attr.endswith("lock") or attr == "condition"


def _receiver_is_storage(node: ast.AST) -> bool:
    if not isinstance(node, (ast.Attribute, ast.Name)):
        return False
    name = ast.unparse(node)
    return name == "storage" or name.endswith("._storage") or name.endswith(".storage") or name == "_storage"


def collect_lock_storage_violations(tree: ast.AST, rel: str) -> list[dict[str, object]]:
    if not any(rel.startswith(prefix) if prefix.endswith("/") else rel == prefix for prefix in LOCK_STORAGE_SCOPE_FILES):
        return []
    violations: list[dict[str, object]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.With, ast.AsyncWith)):
            continue
        if not any(_is_lock_context(item.context_expr) for item in node.items):
            continue
        for child in ast.walk(node):
            if not isinstance(child, ast.Call) or not isinstance(child.func, ast.Attribute):
                continue
            if _receiver_is_storage(child.func.value):
                violations.append(
                    {
                        "file": rel,
                        "line": child.lineno,
                        "call": ast.unparse(child)[:120],
                    }
                )
    return violations


def main() -> int:
    root = Path(sys.argv[1]).resolve()
    src = root / "apps" / "gateway" / "src"
    offenders: list[dict[str, object]] = []
    lock_storage_violations: list[dict[str, object]] = []
    clock_bypass_violations: list[dict[str, object]] = []
    for path in sorted(src.rglob("*.py")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        rel = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        offenders.extend(collect_functions(tree, rel))
        lock_storage_violations.extend(collect_lock_storage_violations(tree, rel))
        clock_bypass_violations.extend(collect_clock_bypass_violations(tree, rel))
    offenders.sort(key=lambda item: (item["file"], item["name"]))
    clock_bypass_violations.sort(key=lambda item: (item["file"], item["line"]))
    print(
        json.dumps(
            {
                "offenders": offenders,
                "lock_storage_violations": lock_storage_violations,
                "clock_bypass_violations": clock_bypass_violations,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
