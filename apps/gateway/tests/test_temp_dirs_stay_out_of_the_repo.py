"""pytest 的临时目录不许落进仓库（本仓无版本控制，落进来就是永久垃圾）。

`pyproject.toml` 的 `addopts` 里一旦写 `--basetemp=.tmp/...` 这种**相对**路径，它会按当前工作
目录解析：在 `apps/gateway` 下跑落进 `apps/gateway/.tmp/`，换个 cwd 就落进别处——同一份配置
产出多堆残渣（实测见过两堆）。所以规则是：**仓库配置里不设 basetemp**；要隔离由调用方给
**绝对**路径（`scripts/runtime/managed_runtime.mjs` 把 basetemp 钉在 `.runtime/tmp/pytest/<run-id>/tmp`，
那才是临时区）。
"""

from __future__ import annotations

import tomllib
from pathlib import Path

_PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def test_the_repo_config_does_not_pin_a_temp_dir_inside_the_repo() -> None:
    config = tomllib.loads(_PYPROJECT.read_text(encoding="utf-8"))
    addopts = str(config["tool"]["pytest"]["ini_options"].get("addopts", ""))

    assert "--basetemp" not in addopts, (
        "basetemp 不许写进仓库配置：相对路径按 cwd 解析，会在仓库里留下测试残渣"
    )
