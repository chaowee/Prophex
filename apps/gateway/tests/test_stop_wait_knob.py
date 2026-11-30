"""`PROPHEX_STOP_WAIT_SECONDS` 只有一个读者（用户裁定「只收旋钮这一处」）。

它曾有两个各读一遍的主人：`AppSettings.stop_wait_seconds`（端口释放那条路用它）与
`local_runtime_core._wait_for_process_exit` 的兜底。兜底不是死支——五个调用点里有四个只传 pid，
所以每次停进程走的就是它。两处各自抄了一份 `5.0`：值今天一致，但"改一端"不会有任何信号。
下面三条把"一端改了另一端必须跟着动"钉死；第四条守着那个 `pid` 守卫（它决定"没有进程要等"
该算等到，而不是白等一场）。
"""

from __future__ import annotations

import os
import time

import pytest

from prophex_gateway.config import (
    DEFAULT_STOP_WAIT_SECONDS,
    AppSettings,
    resolve_stop_wait_seconds,
)
from prophex_gateway.local_runtime_core import _wait_for_process_exit

_ENV_NAME = "PROPHEX_STOP_WAIT_SECONDS"


def test_the_default_is_one_number_with_one_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(_ENV_NAME, raising=False)

    assert resolve_stop_wait_seconds() == DEFAULT_STOP_WAIT_SECONDS
    assert AppSettings.load().stop_wait_seconds == DEFAULT_STOP_WAIT_SECONDS


def test_an_override_moves_both_consumers_together(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(_ENV_NAME, "1.25")

    assert resolve_stop_wait_seconds() == pytest.approx(1.25)
    assert AppSettings.load().stop_wait_seconds == pytest.approx(1.25)


def test_the_exit_wait_fallback_reads_that_same_owner(monkeypatch: pytest.MonkeyPatch) -> None:
    # 窗口压到 0：兜底若还拿着自己那份 5.0，这里会等满五秒——用耗时把"读到了旋钮"
    # 与"什么都没读"分开。（本进程一定还活着，所以等到 0 秒的正确答案是 False。）
    monkeypatch.setenv(_ENV_NAME, "0")
    started = time.monotonic()

    assert _wait_for_process_exit(os.getpid()) is False
    assert time.monotonic() - started < 1.0


def test_no_pid_means_there_was_nothing_to_wait_for(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(_ENV_NAME, "0")

    assert _wait_for_process_exit(None) is True
    assert _wait_for_process_exit(0) is True
