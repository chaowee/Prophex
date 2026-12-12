"""状态文件属主收权与异常 ACL / 只读文件自愈测试。

- **平台无关**：重试只发生一次、且只在修复报告成功时才重试；修不动照原样抛且不留临时文件；
  受托人兜底始终带域/计算机名前缀，避免「计算机名与用户名同名」歧义；受托人为空时绝不剥权。
- **Windows 实测**（真跑 `icacls`）：精确用户 SID（`*S-1-...`）生效；逐文件收权后可正常覆盖与删除；
  只读文件与无本用户读权限的坏 ACL 文件均可在普通用户权限下就地自愈。
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest

from prophex_gateway import local_runtime_core, local_runtime_permissions
from prophex_gateway.local_runtime_core import _unlink_if_exists, _write_json
from prophex_gateway.local_runtime_permissions import (
    _apply_acl,
    _current_process_user_sid,
    _decode_icacls_stream,
    _owner_account,
    _owner_trustee,
    ensure_owner_can_replace,
    restrict_to_owner,
)

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="文件收权走 Windows 的 icacls")


def _icacls(target: Path, *args: str) -> None:
    completed = subprocess.run(["icacls", str(target), *args], capture_output=True, check=False)
    assert completed.returncode == 0, completed.stdout.decode("utf-8", "replace")


def _ace_lines(target: Path) -> list[str]:
    """icacls 输出里逐条 ACE。

    判据是 `:(`——账号名后面紧跟权限圆括号，而那句"已成功处理 N 个文件"的结尾没有它，
    所以这条筛子在本地化输出上同样成立。
    """
    completed = subprocess.run(["icacls", str(target)], capture_output=True, check=False)
    text = _decode_icacls_stream(completed.stdout)
    return [line.strip() for line in text.splitlines() if ":(" in line]


def test_the_retry_happens_once_and_only_when_the_repair_reported_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "local-control.json"
    target.write_text("{}", encoding="utf-8")
    calls = {"replace": 0, "repair": 0}
    real_replace = os.replace

    def flaky_replace(src: Path, dst: Path) -> None:
        calls["replace"] += 1
        if calls["replace"] == 1:
            raise PermissionError(5, "拒绝访问。")
        real_replace(src, dst)

    def repair(path: Path) -> bool:
        calls["repair"] += 1
        return True

    monkeypatch.setattr(os, "replace", flaky_replace)
    monkeypatch.setattr(local_runtime_core, "ensure_owner_can_replace", repair)

    _write_json(target, {"gateway_pid": 202})

    # 一次拒绝 → 一次修复 → 一次重试；修完不再多试。
    assert calls == {"replace": 2, "repair": 1}
    assert json.loads(target.read_text(encoding="utf-8")) == {"gateway_pid": 202}


def test_a_repair_that_reports_failure_propagates_and_leaves_no_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "local-control.json"
    target.write_text("{}", encoding="utf-8")

    def always_denied(src: Path, dst: Path) -> None:
        raise PermissionError(5, "拒绝访问。")

    monkeypatch.setattr(os, "replace", always_denied)
    monkeypatch.setattr(local_runtime_core, "ensure_owner_can_replace", lambda _path: False)

    with pytest.raises(PermissionError):
        _write_json(target, {"gateway_pid": 202})

    # 修不动就是修不动：异常照抛，且 mkstemp 留下的临时文件必须清掉（否则状态目录里堆残渣）。
    assert list(tmp_path.glob(".tmp-*")) == []
    assert target.read_text(encoding="utf-8") == "{}"


def test_the_repair_reports_it_did_nothing_when_the_target_is_absent(tmp_path: Path) -> None:
    assert ensure_owner_can_replace(tmp_path / "absent.json") is False


def test_a_denied_delete_is_retried_once_after_the_same_repair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """删除侧复用同一条属主权限修复，避免只读控制文件清不掉。"""
    target = tmp_path / "local-control.json"
    target.write_text("{}", encoding="utf-8")
    calls = {"unlink": 0, "repair": 0}
    real_unlink = os.unlink

    def flaky_unlink(path: str | os.PathLike[str], *args: object, **kwargs: object) -> None:
        calls["unlink"] += 1
        if calls["unlink"] == 1:
            raise PermissionError(5, "拒绝访问。")
        real_unlink(path)

    def repair(_path: Path) -> bool:
        calls["repair"] += 1
        return True

    monkeypatch.setattr(os, "unlink", flaky_unlink)
    monkeypatch.setattr(local_runtime_core, "ensure_owner_can_replace", repair)

    assert _unlink_if_exists(target) is True
    assert calls == {"unlink": 2, "repair": 1}
    assert not target.exists()


def test_a_repair_that_reports_failure_keeps_the_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "local-control.json"
    target.write_text("{}", encoding="utf-8")

    def always_denied(path: object, *args: object, **kwargs: object) -> None:
        raise PermissionError(5, "拒绝访问。")

    monkeypatch.setattr(os, "unlink", always_denied)
    monkeypatch.setattr(local_runtime_core, "ensure_owner_can_replace", lambda _path: False)

    assert _unlink_if_exists(target) is False
    assert target.read_text(encoding="utf-8") == "{}"


def test_owner_account_qualifies_domain_to_avoid_same_computer_username_ambiguity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("COMPUTERNAME", "MYSTIFOR")
    monkeypatch.setenv("USERDOMAIN", "MYSTIFOR")
    monkeypatch.setenv("USERNAME", "Mystifor")
    assert _owner_account() == "MYSTIFOR\\Mystifor"

    monkeypatch.delenv("USERDOMAIN", raising=False)
    assert _owner_account() == "MYSTIFOR\\Mystifor"

    monkeypatch.setenv("USERDOMAIN", "CORP")
    monkeypatch.setenv("COMPUTERNAME", "WS01")
    monkeypatch.setenv("USERNAME", "Alice")
    assert _owner_account() == "CORP\\Alice"


@windows_only
def test_empty_trustee_skips_icacls_instead_of_stripping_inheritance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    target = tmp_path / ".token"
    target.write_text("secret-token-value", encoding="utf-8")
    called = False

    def spy_apply(*_args: object, **_kwargs: object) -> bool:
        nonlocal called
        called = True
        return True

    monkeypatch.setattr(local_runtime_permissions, "_owner_trustee", lambda: "")
    monkeypatch.setattr(local_runtime_permissions, "_apply_acl", spy_apply)
    caplog.set_level(logging.WARNING, logger="prophex_gateway.local_runtime_permissions")

    restrict_to_owner(target)
    assert ensure_owner_can_replace(target) is False
    assert called is False
    assert any("owner trustee" in record.getMessage() for record in caplog.records)


@windows_only
def test_current_process_user_sid_returns_exact_sid_and_trustee_uses_star_prefix() -> None:
    """64 位 Windows 上必须成功拿到带用户 RID 的精确 SID，不能静默回退裸用户名。"""
    sid = _current_process_user_sid()
    assert sid is not None
    assert sid.startswith("S-1-")
    assert len(sid.split("-")) >= 4
    assert _owner_trustee() == f"*{sid}"


@windows_only
def test_a_file_left_read_only_is_repaired_in_place(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    target = state_dir / "local-control.json"
    target.write_text("{}", encoding="utf-8")

    # 复刻仅给只读并切断继承的状态：覆盖会触发 WinError 5，必须由就地修复接管。
    _icacls(target, "/inheritance:r", "/grant:r", f"{_owner_trustee()}:R")
    assert any("(R)" in line for line in _ace_lines(target))

    _write_json(target, {"gateway_pid": 202})

    assert json.loads(target.read_text(encoding="utf-8")) == {"gateway_pid": 202}


@windows_only
def test_a_read_only_file_can_also_be_deleted(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    target = state_dir / "local-control.json"
    target.write_text("{}", encoding="utf-8")
    _icacls(target, "/inheritance:r", "/grant:r", f"{_owner_trustee()}:R")

    assert _unlink_if_exists(target) is True
    assert not target.exists()


@windows_only
def test_an_unreadable_locked_out_file_is_repaired_by_owner_sid(tmp_path: Path) -> None:
    """复现同名机器把 DACL 锁成当前用户无读权限的场景：属主用精确 SID 无需管理员即可自愈。"""
    target = tmp_path / ".token"
    target.write_text("preserved-token-123456", encoding="utf-8")
    # /inheritance:r 剥离全部继承 ACE 后 DACL 为空，当前用户无法读取但仍保有属主 WRITE_DAC。
    _icacls(target, "/inheritance:r")
    with pytest.raises(PermissionError):
        target.read_text(encoding="utf-8")

    assert ensure_owner_can_replace(target) is True
    assert target.read_text(encoding="utf-8") == "preserved-token-123456"
    lines = _ace_lines(target)
    assert len(lines) == 1
    assert _owner_account().lower() in lines[0].lower()
    assert "(M)" in lines[0]


@windows_only
def test_a_restricted_control_file_stays_owner_only_and_still_rewritable(tmp_path: Path) -> None:
    """逐文件收权后仅保留当前账户 modify，且下一轮覆盖与删除均正常。"""
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    target = state_dir / "local-control.json"

    _write_json(target, {"gateway_pid": 202})
    restrict_to_owner(target)

    lines = _ace_lines(target)
    assert len(lines) == 1, f"收权之后不该还有别的账户：{lines}"
    assert _owner_account().lower() in lines[0].lower()
    assert "(M)" in lines[0]

    _write_json(target, {"gateway_pid": 303})
    assert json.loads(target.read_text(encoding="utf-8")) == {"gateway_pid": 303}
    assert _unlink_if_exists(target) is True


@windows_only
def test_a_failed_icacls_logs_what_icacls_said(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """失败要留痕到能排查：icacls 的原因走 stderr，只留退出码等于什么都没留。"""
    caplog.set_level(logging.WARNING, logger="prophex_gateway.local_runtime_permissions")

    account = f"{_owner_trustee()}:M"
    assert _apply_acl(tmp_path / "absent.json", "/grant:r", account, subject="probe") is False

    messages = [record.getMessage() for record in caplog.records]
    assert messages, "收权失败必须留痕"
    detail = messages[0].rsplit(": ", 1)[1]
    assert detail.strip(), f"告警里只有退出码、没有 icacls 自己的原因：{messages[0]}"
