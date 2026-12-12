import subprocess
import sys
from pathlib import Path

import pytest

from prophex_gateway.config import AppSettings
from prophex_gateway.local_runtime_permissions import _owner_trustee


def test_development_token_is_reused_from_local_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.delenv("PROPHEX_LOCAL_TOKEN", raising=False)

    first = AppSettings.load()
    second = AppSettings.load()

    assert first.token == second.token
    assert (tmp_path / "state" / ".token").read_text(encoding="utf-8") == first.token


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 坏 ACL 自愈依赖 icacls")
def test_development_token_self_heals_locked_out_acl_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state_dir = tmp_path / "state"
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(state_dir))
    monkeypatch.delenv("PROPHEX_LOCAL_TOKEN", raising=False)

    first = AppSettings.load()
    token_file = state_dir / ".token"
    # 移除显式属主 ACE 且切断继承，模拟异常 ACL 导致当前属主无法读取 .token 的场景。
    completed = subprocess.run(
        ["icacls", str(token_file), "/inheritance:r", "/remove:g", _owner_trustee()],
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0
    with pytest.raises(PermissionError):
        token_file.read_text(encoding="utf-8")

    recovered = AppSettings.load()
    assert recovered.token == first.token
    assert token_file.read_text(encoding="utf-8").strip() == first.token


def test_production_token_requires_24_chars(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_ENV", "production")

    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "short-token-12ch")
    with pytest.raises(ValueError, match="at least 24 characters"):
        AppSettings.load()

    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "a-secure-production-token-of-32-chars")
    settings = AppSettings.load()
    assert len(settings.token) >= 24


def test_web_serving_config_defaults_and_normalization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.delenv("PROPHEX_SERVE_WEB", raising=False)
    monkeypatch.delenv("PROPHEX_WEB_DIST", raising=False)
    monkeypatch.delenv("PROPHEX_WEB_LOG_LEVEL", raising=False)

    defaults = AppSettings.load()
    assert defaults.serve_web is False
    assert defaults.web_dist_dir is None
    assert defaults.web_log_level == "info"

    monkeypatch.setenv("PROPHEX_SERVE_WEB", "true")
    monkeypatch.setenv("PROPHEX_WEB_DIST", str(tmp_path / "dist"))
    monkeypatch.setenv("PROPHEX_WEB_LOG_LEVEL", "warning")
    configured = AppSettings.load()
    assert configured.serve_web is True
    assert configured.web_dist_dir == tmp_path / "dist"
    assert configured.web_log_level == "warn"

    monkeypatch.setenv("PROPHEX_WEB_LOG_LEVEL", "verbose")
    assert AppSettings.load().web_log_level == "info"


def test_market_config_defaults_and_clamping(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))

    settings = AppSettings.load()
    assert settings.binance_request_weight_budget_per_minute == 1200
    assert settings.candle_cache_max_pages_per_request == 2
    assert settings.candle_auto_fill_limit == 10000

    monkeypatch.setenv("PROPHEX_BINANCE_REQUEST_WEIGHT_BUDGET_PER_MINUTE", "99999")
    monkeypatch.setenv("PROPHEX_CANDLE_CACHE_MAX_PAGES", "99")
    monkeypatch.setenv("PROPHEX_CANDLE_AUTO_FILL_LIMIT", "1")
    clamped = AppSettings.load()
    assert clamped.binance_request_weight_budget_per_minute == 2400
    assert clamped.candle_cache_max_pages_per_request == 10
    assert clamped.candle_auto_fill_limit == 1000
