"""状态目录收权与"被收成只读的文件"自愈。

这一格是本仓唯一"自己把自己锁住"的事故点：逐文件的 `/grant:r :R` 收权之后，写路径下一轮
`os.replace` 覆盖同一个文件就是 `WinError 5`（覆盖需要删除权），于是**每次启动**都倒在那里、
而运行时其实已经起来了。所以这里的用例分两层钉：

- **平台无关**：重试只发生一次、且只在"修成功"时才重试；修不动就照原样抛且不留临时文件。
- **Windows 实测**（真跑 `icacls`）：目录收权之后"建 → 覆盖 → 删"整条写路径照常走通；新文件
  继承同一格权限（以后新增的状态文件不会漏）；而旧版本留下的只读文件会被就地修好并能覆盖。
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest

from prophex_gateway import local_runtime_core
from prophex_gateway.local_runtime_core import _unlink_if_exists, _write_json
from prophex_gateway.local_runtime_permissions import (
    _apply_acl,
    _owner_account,
    ensure_owner_can_replace,
    harden_state_dir,
    restrict_to_owner,
)

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="目录收权走 Windows 的 icacls")


def _icacls(target: Path, *args: str) -> None:
    completed = subprocess.run(["icacls", str(target), *args], capture_output=True, check=False)
    assert completed.returncode == 0, completed.stdout.decode("utf-8", "replace")


def _ace_lines(target: Path) -> list[str]:
    """icacls 输出里逐条 ACE。

    判据是 `:(`——账号名后面紧跟权限圆括号，而那句"已成功处理 N 个文件"的结尾没有它，
    所以这条筛子在本地化输出上同样成立（`text=True` 反而会按 ANSI 代码页解码崩掉）。
    """
    completed = subprocess.run(["icacls", str(target)], capture_output=True, check=False)
    text = completed.stdout.decode("utf-8", "replace")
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
    """`stop` 的清理不走写路径，所以删除侧要有同一条修复——否则只读控制文件会让它清不掉。"""
    target = tmp_path / "local-control.json"
    target.write_text("{}", encoding="utf-8")
    calls = {"unlink": 0, "repair": 0}
    real_unlink = os.unlink

    def flaky_unlink(path: object, *args: object, **kwargs: object) -> None:
        calls["unlink"] += 1
        if calls["unlink"] == 1:
            raise PermissionError(5, "拒绝访问。")
        real_unlink(path)  # type: ignore[arg-type]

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


@windows_only
def test_the_write_path_still_works_inside_a_hardened_state_dir(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    state_dir.mkdir()

    harden_state_dir(state_dir)

    target = state_dir / "local-control.json"
    _write_json(target, {"gateway_pid": 202})
    # 覆盖那一轮才是事故点：目录收起之前它就已经在了。
    _write_json(target, {"gateway_pid": 303})
    assert json.loads(target.read_text(encoding="utf-8")) == {"gateway_pid": 303}
    # stop 的清理也要过得去（旧的只读收权连 unlink 都拒）。
    target.unlink()
    assert not target.exists()

    # 新文件继承同一格权限：这正是"目录收权"相对"逐文件收权"的全部好处。
    inherited = state_dir / "discovery.json"
    _write_json(inherited, {"pid": 303})
    inherited_lines = _ace_lines(inherited)
    assert len(inherited_lines) == 1, f"新文件应只继承本账户那一格：{inherited_lines}"
    assert _owner_account() in inherited_lines[0]
    assert "(I)(M)" in inherited_lines[0]


@windows_only
def test_a_file_left_read_only_by_the_old_tightening_is_repaired_in_place(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    harden_state_dir(state_dir)
    target = state_dir / "local-control.json"
    target.write_text("{}", encoding="utf-8")

    # 旧版本收权逐字复刻：只给读，且切断继承——它连目录级收权也挡得住（显式 ACE 不吃继承），
    # 所以目录收权本身救不了已经这样的一份（实测仍是 WinError 5）。
    _icacls(target, "/inheritance:r", "/grant:r", f"{_owner_account()}:R")
    assert any("(R)" in line for line in _ace_lines(target))

    _write_json(target, {"gateway_pid": 202})

    assert json.loads(target.read_text(encoding="utf-8")) == {"gateway_pid": 202}
    # 覆盖过的那份是**新文件**（临时文件改名过来的），它的权限来自目录——所以既要修得动，
    # 也要仍然只有本账户：自愈给的是 modify，不是 `/reset` 那种退回继承的做法。
    lines = _ace_lines(target)
    assert len(lines) == 1, f"自愈给别的账户留了门：{lines}"
    assert _owner_account() in lines[0]
    assert "(M)" in lines[0]


@windows_only
def test_a_read_only_file_can_also_be_deleted(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    target = state_dir / "local-control.json"
    target.write_text("{}", encoding="utf-8")
    _icacls(target, "/inheritance:r", "/grant:r", f"{_owner_account()}:R")

    # stop 的清理走这条路：它不写文件，所以只有 unlink 侧的修复能救它。
    assert _unlink_if_exists(target) is True
    assert not target.exists()


@windows_only
def test_the_hardened_directory_belongs_to_the_current_account_only(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    state_dir.mkdir()

    harden_state_dir(state_dir)

    lines = _ace_lines(state_dir)
    assert len(lines) == 1, f"收权后目录上应只剩本账户这一格：{lines}"
    assert _owner_account() in lines[0]
    assert "(OI)(CI)(M)" in lines[0]


@windows_only
def test_a_restricted_control_file_stays_owner_only_and_still_rewritable(tmp_path: Path) -> None:
    """控制文件那一格的正面用例：收权之后**下一次启动还写不写得进去**。

    这就是出事的那条路径——旧的收权给只读，于是"写完 → 收权 → 下一轮覆盖"在第二轮就断。
    """
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    target = state_dir / "local-control.json"

    _write_json(target, {"gateway_pid": 202})
    restrict_to_owner(target)

    lines = _ace_lines(target)
    assert len(lines) == 1, f"收权之后不该还有别的账户：{lines}"
    assert _owner_account() in lines[0]
    assert "(M)" in lines[0]

    # 覆盖、删除都要过得去：只读收权会把这两件一起拒掉。
    _write_json(target, {"gateway_pid": 303})
    assert json.loads(target.read_text(encoding="utf-8")) == {"gateway_pid": 303}
    assert _unlink_if_exists(target) is True


@windows_only
def test_a_failed_icacls_logs_what_icacls_said(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """失败要留痕到能排查：icacls 的原因走 stderr，只留退出码等于什么都没留。"""
    caplog.set_level(logging.WARNING, logger="prophex_gateway.local_runtime_permissions")

    account = f"{os.environ.get('USERNAME', 'prophex')}:M"
    assert _apply_acl(tmp_path / "absent.json", "/grant:r", account, subject="probe") is False

    messages = [record.getMessage() for record in caplog.records]
    assert messages, "收权失败必须留痕"
    detail = messages[0].rsplit(": ", 1)[1]
    assert detail.strip(), f"告警里只有退出码、没有 icacls 自己的原因：{messages[0]}"


@windows_only
def test_a_missing_directory_is_not_created_by_the_hardening(tmp_path: Path) -> None:
    missing = tmp_path / "nope"

    harden_state_dir(missing)

    # 收权不该成为创建目录的理由：doctor / status 也会走这一句。
    assert not missing.exists()
