"""persona 四个旋钮的唯一读者是 `AppSettings`（用户裁定）。

过去 `PersonaRunnerService` 的构造器里还各自 `os.environ.get` 一遍：生产链路上那条路永远取不到
（`runtime.py` 把值全部从设置传进来），但它留下了"同一个旋钮两种校验"——设置层钳 `1..64`，
服务层再钳一次，而 `PROPHEX_PERSONA_MAX_QUEUE_SIZE` 更是**只有服务读**、`AppSettings` 连字段都没有。
四个旋钮都在同一处读、同一处校验，所以这一条钉的就是它们真的能从环境走到设置字段。
"""

from __future__ import annotations

import pytest

from prophex_gateway.config import AppSettings


def test_all_four_persona_knobs_reach_the_settings_layer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROPHEX_PERSONA_MAX_WORKERS", "12")
    monkeypatch.setenv("PROPHEX_PERSONA_MAX_QUEUE_SIZE", "7")
    monkeypatch.setenv("PROPHEX_PERSONA_CACHE_TTL", "3.5")
    monkeypatch.setenv("PROPHEX_PERSONA_CACHE_MAX", "50")

    settings = AppSettings.load()

    assert settings.persona_executor_max_workers == 12
    assert settings.persona_max_queue_size == 7
    assert settings.persona_cache_ttl_seconds == 3.5
    assert settings.persona_cache_max_entries == 50


def test_the_worker_count_is_clamped_exactly_where_it_is_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 钳制只有**一处**（设置层）。以前设置层与服务层各钳一次，值相同所以从不显形，
    # 但它意味着"改一端"不会有任何信号。
    monkeypatch.setenv("PROPHEX_PERSONA_MAX_WORKERS", "1000")
    assert AppSettings.load().persona_executor_max_workers == 64
    monkeypatch.setenv("PROPHEX_PERSONA_MAX_WORKERS", "0")
    assert AppSettings.load().persona_executor_max_workers == 1
