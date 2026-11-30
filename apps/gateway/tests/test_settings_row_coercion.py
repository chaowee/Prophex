"""读库里那一行设置时的两条纪律：**分段回落**与**capabilities 现算**。

从 `test_single_deepseek_settings.py` 拆出来（那个文件贴着 750 行预算，**预算不抬，超了就拆**），
也因为问的问题不一样：那边问"这一段怎么读"，这里问"**读不出来的东西会不会牵连别的**"。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from prophex_gateway.config import AppSettings
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.settings.settings_service import SettingsService


def _single_deepseek_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> AppSettings:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "settings-row-test-token")
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    return AppSettings.load()


def test_one_unreadable_section_does_not_take_the_other_sections_down_with_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """一段读不出来：**它自己**回默认值，其余段照旧，而且那一行**不回写**。

    一段坏掉不许牵连别的段：共用一个 try/except 且不置"带不回来"旗标的读法，
    会把读得出内容的段一起换成默认值还写回库，用户库里本来完全有效的
    system / workflow_defaults 就此消失。
    """
    app_settings = _single_deepseek_settings(monkeypatch, tmp_path)
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    # trading_profile 那一段故意写坏（风险值 0 不在 `(0, 100]`），其余两段是**有效且非默认**的值。
    # `model` 那一段要在：没有它，`_load_settings_payload` 会把整行当成"不是设置行"直接回默认
    # （真行总带着它），那样这条用例验的就不是分段回落了。
    stored = json.dumps(
        {
            "model": {"model": "deepseek-flash", "temperature": "1.0"},
            "system": {
                "language": "zh-CN",
                "gateway_sync_interval_seconds": 45,
            },
            "workflow_defaults": {"queue_timeout_seconds": 90},
            "trading_profile": {"risk_per_trade_percent": "0"},
        }
    )
    storage.upsert_settings_payload("global", stored)

    service = SettingsService(storage, app_settings)
    service.initialize()

    settings = service.get()
    assert settings.system.gateway_sync_interval_seconds == 45, "system 段必须保住"
    assert settings.workflow_defaults.queue_timeout_seconds == 90, "workflow_defaults 段必须保住"
    assert settings.trading_profile.risk_per_trade_percent == "5", "坏掉的那一段回默认值"
    # 那一行**原样留着**：本次读不出形状就不覆盖它（这是密钥、也是用户配置的唯一副本），
    # 并由 capabilities 如实告诉设置页"读不出来的那一段按默认值显示"。
    assert storage.get_settings_payload("global") == stored
    assert settings.capabilities.settings_payload_unrecoverable is True


def test_a_section_that_is_simply_absent_is_not_reported_as_unrecoverable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """旧载荷里**没有**这一段，是正常的，不是"带不回来"。

    两者的后果完全不同：前者只是用默认值（设置页不该报警），后者要保住库里的字节并说破。
    `trading_profile` 就是后加的一段，所以这条判据在升级路径上一定会被走到。
    """
    app_settings = _single_deepseek_settings(monkeypatch, tmp_path)
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    stored = json.dumps({"model": {"model": "deepseek-flash"}, "system": {"language": "zh-CN"}})
    storage.upsert_settings_payload("global", stored)

    service = SettingsService(storage, app_settings)
    service.initialize()

    settings = service.get()
    assert settings.trading_profile.risk_per_trade_percent == "5"
    assert settings.capabilities.settings_payload_unrecoverable is False


def test_capabilities_are_derived_on_both_read_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`get_internal` 与 `get` 读同一份派生能力。

    它的读者是诊断摘要与诊断导出；两边各报一套会把"这一页看到的"与"导出包里写的"分开。
    指标检查已常开，能力块里不再有那个恒真旗标。
    """
    app_settings = _single_deepseek_settings(monkeypatch, tmp_path)
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    service = SettingsService(storage, app_settings)
    service.initialize()

    for snapshot in (service.get(), service.get_internal()):
        capabilities = snapshot.capabilities
        assert capabilities.chat_vision_models == ["deepseek-flash"]
        assert capabilities.settings_payload_unrecoverable is False
        assert "indicator_check" not in capabilities.model_dump()


def test_a_stored_workflow_defaults_with_retired_pipeline_keys_reads_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`workflow_defaults` 段里的已退役流程键在读取时被显式丢弃：超时键照常生效，
    整段不回落、也不置「带不回来」旗标；启动规范化把库行里的退役键清掉。"""
    app_settings = _single_deepseek_settings(monkeypatch, tmp_path)
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    stored = json.dumps(
        {
            "model": {"model": "deepseek-flash"},
            "workflow_defaults": {
                "core_steps": ["technical", "sentiment"],
                "debate_rounds": 2,
                "include_judge": False,
                "queue_timeout_seconds": 120,
            },
        }
    )
    storage.upsert_settings_payload("global", stored)

    service = SettingsService(storage, app_settings)
    service.initialize()

    settings = service.get()
    assert settings.workflow_defaults.queue_timeout_seconds == 120, "超时键照常生效"
    assert settings.capabilities.settings_payload_unrecoverable is False, "退役键不是读不出来"
    persisted = json.loads(storage.get_settings_payload("global") or "{}")
    assert persisted["workflow_defaults"] == {
        "provider_request_timeout_seconds": 1800,
        "analysis_global_timeout_seconds": 7200,
        "queue_timeout_seconds": 120,
    }
