"""`OpenProcess` 的两种失败有相反的含义（R10f / §11.4 那一格里最坏的一条）。

原实现把"拿不到句柄"一律当成"进程不在了"。而 `ERROR_ACCESS_DENIED` 说的是另一件事：
进程活着，只是当前账户开不了它的句柄。混淆这两者的表现是 `stop` 以为自己那个子进程早退了，
于是端口还占着却没人管——不是报错，是一个安静的错判。

这条测试刻意只喂 `(handle_opened, last_error)` 两个布尔/整数：判据是纯函数，
不需要真起进程、也不需要 `ctypes`，所以在任何平台上都跑得起来。
"""

from __future__ import annotations

import pytest

from prophex_gateway.local_runtime_core import (
    _ERROR_ACCESS_DENIED,
    _open_process_says_alive,
)

_ERROR_INVALID_PARAMETER = 87
_ERROR_INVALID_HANDLE = 6


@pytest.mark.parametrize(
    ("handle_opened", "last_error", "alive"),
    [
        # 拿到句柄：活着，错误码 irrelevant。
        (True, 0, True),
        (True, _ERROR_INVALID_HANDLE, True),
        # 活着但属于别的账户 / 更高完整性级别：这不是"已死"。
        (False, _ERROR_ACCESS_DENIED, True),
        # 真没了：按"不在"处理，宁可多做一次清理。
        (False, _ERROR_INVALID_PARAMETER, False),
        (False, 0, False),
    ],
)
def test_only_access_denied_counts_as_alive_while_unopened(
    handle_opened: bool, last_error: int, alive: bool
) -> None:
    assert _open_process_says_alive(handle_opened, last_error) is alive


def test_the_two_failure_codes_are_not_the_same_thing() -> None:
    # 这一条把 bug 本身钉住：两条错误码必须给出**相反**的答案。
    assert _open_process_says_alive(False, _ERROR_ACCESS_DENIED) is True
    assert _open_process_says_alive(False, _ERROR_INVALID_PARAMETER) is False
