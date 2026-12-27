"""`PROPHEX_STOP_WAIT_SECONDS` 只有一个解析入口，默认值与设置模型共用同一处。"""

from __future__ import annotations

import pytest

from prophex_gateway.config import (
    DEFAULT_STOP_WAIT_SECONDS,
    AppSettings,
    resolve_stop_wait_seconds,
)

_ENV_NAME = "PROPHEX_STOP_WAIT_SECONDS"


def test_the_default_is_one_number_with_one_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(_ENV_NAME, raising=False)

    assert resolve_stop_wait_seconds() == DEFAULT_STOP_WAIT_SECONDS
    assert AppSettings.load().stop_wait_seconds == DEFAULT_STOP_WAIT_SECONDS


def test_an_override_moves_both_consumers_together(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(_ENV_NAME, "1.25")

    assert resolve_stop_wait_seconds() == pytest.approx(1.25)
    assert AppSettings.load().stop_wait_seconds == pytest.approx(1.25)
