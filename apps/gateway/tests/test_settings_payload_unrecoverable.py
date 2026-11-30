"""第三态：库里那一行本轮带不回来（设置加载纪律）。

这一页的默认值运行必须**说出来**；写成功之后提示必须消失并留下覆盖痕迹。
"""

from pathlib import Path

import pytest
from test_single_deepseek_settings import _single_deepseek_settings

from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.settings.settings_service import SettingsService


def test_the_page_is_told_when_the_stored_row_did_not_come_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """默认值运行必须**说出来**：否则那一页看起来就是"我的设置长这样"。

    对照两半一起测：正常启动必须报 `False`，不然这条提示会常驻、第三态就变成噪声。
    """
    broken = _single_deepseek_settings(monkeypatch, tmp_path)
    storage = SQLiteStorage(broken.paths.database_file)
    storage.initialize()
    storage.upsert_settings_payload("global", '{"model": {"temperature": ')
    service = SettingsService(storage, broken)
    # 还没启动：这一轮什么都没读过，因此没有"带不回来"这个事实——默认值运行不等于失败运行。
    assert service.get().capabilities.settings_payload_unrecoverable is False

    service.initialize()
    assert service.get().capabilities.settings_payload_unrecoverable is True

    healthy = _single_deepseek_settings(monkeypatch, tmp_path / "healthy")
    healthy_storage = SQLiteStorage(healthy.paths.database_file)
    healthy_storage.initialize()
    healthy_service = SettingsService(healthy_storage, healthy)
    healthy_service.initialize()
    assert healthy_service.get().capabilities.settings_payload_unrecoverable is False


def test_saving_over_an_unreadable_row_ends_the_notice_and_records_the_overwrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """写成功之后，"那一行还是原样"这句话就不成立了——提示必须随之消失并留下痕迹。

    留着它是在反着撒谎；删掉日志那一行则让"原始字节没了"这件事只剩用户的记忆。
    """
    app_settings = _single_deepseek_settings(monkeypatch, tmp_path)
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    corrupt = '{"model": {"temperature": '
    storage.upsert_settings_payload("global", corrupt)
    log_service = LogService(app_settings.paths.state_dir / "logs" / "gateway.log")
    log_service.initialize()
    service = SettingsService(storage, app_settings, log_service)
    service.initialize()
    assert service.get().capabilities.settings_payload_unrecoverable is True

    service.reset()

    assert service.get().capabilities.settings_payload_unrecoverable is False
    assert storage.get_settings_payload("global") != corrupt
    warnings = [
        entry
        for entry in log_service.list_recent(limit=50)
        if entry.level == "WARNING" and entry.source == "gateway.settings"
    ]
    assert any("覆盖" in entry.message for entry in warnings)
