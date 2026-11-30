"""源码模式的前端按需构建。

启动不再每次跑 `tsc -b` + `vite build` + `vite preview`：先比较 `dist/.prophex-build.json`
与当前源码指纹，只有产物过期时才构建一次；构建完成后由 Gateway 同源托管 dist。
类型与样式预算仍由 `pnpm check` 的门禁负责。
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path

from prophex_gateway.local_runtime_core import LocalPaths

logger = logging.getLogger(__name__)

_BUILD_STATE_SCRIPT = Path("scripts") / "build-state.mjs"
_TOKENS_SCRIPT = Path("scripts") / "generate-tokens.mjs"
_STYLE_CHECK_SCRIPT = Path("scripts") / "check-style-usage.mjs"
_VITE_ENTRY = Path("node_modules") / "vite" / "bin" / "vite.js"


class WebBuildError(RuntimeError):
    """前端产物无法确认或构建失败；启动应中止，不能带着旧产物假装成功。"""


def _resolve_node() -> str:
    candidates = ["node.exe", "node"] if os.name == "nt" else ["node"]
    for candidate in candidates:
        resolved = shutil.which(candidate)
        if resolved and "WindowsApps" not in resolved:
            return resolved
    raise WebBuildError("Web start requires Node.js. Install Node.js, then run this command again.")


def _run_node(node: str, args: list[str], *, cwd: Path) -> None:
    completed = subprocess.run([node, *args], cwd=cwd, check=False)
    if completed.returncode != 0:
        raise WebBuildError(f"Web build command failed with exit code {completed.returncode}.")


def _build_is_fresh(node: str, apps_web: Path) -> bool:
    result = subprocess.run(
        [node, str(apps_web / _BUILD_STATE_SCRIPT), "check"],
        cwd=apps_web,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    output = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
    if result.returncode == 0:
        logger.info("Web assets up to date")
        return True
    if result.returncode == 1:
        logger.info("Web assets need rebuild: %s", output or "stale")
        return False
    raise WebBuildError(f"Web build state check failed: {output or result.returncode}")


def ensure_web_build(paths: LocalPaths) -> None:
    """确认 dist 与源码一致；过期时只跑 Vite，构建插件负责写回指纹。"""
    apps_web = paths.apps_web
    node = _resolve_node()
    if _build_is_fresh(node, apps_web):
        return

    tokens_script = apps_web / _TOKENS_SCRIPT
    if tokens_script.is_file():
        _run_node(node, [str(tokens_script)], cwd=apps_web)
    style_script = apps_web / _STYLE_CHECK_SCRIPT
    if style_script.is_file():
        _run_node(node, [str(style_script)], cwd=apps_web)

    vite_entry = apps_web / _VITE_ENTRY
    if not vite_entry.is_file():
        raise WebBuildError(
            "Web build requires apps/web/node_modules/vite. Run pnpm install, then try again."
        )
    _run_node(
        node,
        [
            str(vite_entry),
            "build",
            "--config",
            "vite.config.ts",
            "--configLoader",
            "runner",
        ],
        cwd=apps_web,
    )
    if not _build_is_fresh(node, apps_web):
        raise WebBuildError("Web build finished without recording a fresh build stamp.")
