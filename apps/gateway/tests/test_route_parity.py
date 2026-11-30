"""跨端契约的另一半：**前端调用的每一个 `/api/v1/...` 都必须在网关真的注册过**。

网关侧每个端点都有自己的路由测试在打，界面侧也有客户端测试，但两边**各自成立不等于对得上**：
把路由改个名、或把某段路径拆开重组，网关那 778 条照样全绿，而界面上表现成一串
"这次没读到"——404 被诚实的失败态包住了，看不出底下是契约断了。这一条把那个缝钉住。

口径与限制（照实写，免得下一轮误以为它比实际更强）：
- 只比**路径**，不比方法：方法错配的表现是 405/422，另由路由测试与集成用例覆盖。
- 客户端把 id 插在 `${}` 里，所以比对的是**静态前缀**（遇到第一个 `{param}` 之前的每一段）；
  路径尾随的查询串与插值段不参与比对。
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

from fastapi.routing import APIRoute, APIWebSocketRoute
from starlette.routing import BaseRoute, Mount

from prophex_gateway.app import create_app

WEB_SRC = Path(__file__).resolve().parents[3] / "apps" / "web" / "src"

# 从 `/api/v1` 起，只吃 URL 字符，遇到引号 / 空白 / 查询串 / 插值起点为止。
# 字符集必须收紧：早先用"非空白非引号"，注释里那句中文接着路径写就会被整段吞进来。
_PATH_IN_SOURCE = re.compile(r"/api/v1[A-Za-z0-9._/%-]*")


def _web_request_paths() -> set[str]:
    """界面源码里出现过的 `/api/v1/...` 字面量（测试夹具与注释不参与）。"""
    paths: set[str] = set()
    for file in sorted(WEB_SRC.rglob("*.ts*")):
        if ".test." in file.name:
            continue
        for match in _PATH_IN_SOURCE.finditer(file.read_text(encoding="utf-8")):
            raw = match.group(0).rstrip("/")
            if "*" in raw or ":" in raw:  # 通配写法或路由参数串不是"调用出去的路径"
                continue
            paths.add(raw)
    return paths


def _registered_static_prefixes() -> set[str]:
    """每个注册过的路由，取出"第一个路径参数之前"的全部静态前缀。

    这里**不需要**任何 env：debug 那一路总是挂载、也没有启用闸门，
    所以路由表就是"界面可能调到的一切"。
    """
    prefixes: set[str] = set()

    def collect(routes: Iterable[BaseRoute]) -> None:
        for route in routes:
            if isinstance(route, Mount):
                collect(route.routes)
                continue
            if not isinstance(route, (APIRoute, APIWebSocketRoute)):
                continue
            built = ""
            for segment in route.path.split("/")[1:]:
                if segment.startswith("{"):
                    break
                built += "/" + segment
                prefixes.add(built)

    collect(create_app().routes)
    return prefixes


def test_the_web_only_calls_paths_the_gateway_registers() -> None:
    """契约缝：界面发出的每个前缀都得是某条已注册路由的静态前缀。"""
    web_paths = _web_request_paths()
    registered = _registered_static_prefixes()

    # 两条"别是空集"的自证：空集会让这个测试以"全绿"的方式失效。
    assert len(web_paths) >= 20, f"只从界面里抓到 {len(web_paths)} 条路径，抽取口径八成漂了"
    assert len(registered) >= 20, f"只从网关里抓到 {len(registered)} 个前缀，路由收集口径八成漂了"

    unmatched = sorted(web_paths - registered)
    assert not unmatched, (
        "界面在调不存在的路径（表现会是'这次没读到'，实际是契约断了）：" + ", ".join(unmatched)
    )
