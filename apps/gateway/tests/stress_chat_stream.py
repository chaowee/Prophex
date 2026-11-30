"""SSE 正文合并的压力脚本。

文件名不以 `test_` 开头，pytest 默认不收集——它不进 15 段门禁，只在改动 live
流/广播/订阅队列后手动跑一次：

    cd apps/gateway
    ..\\..\\.runtime\\python\\windows-x64\\venv\\Scripts\\python.exe tests\\stress_chat_stream.py

它用真实 `ChatAgentLoop` + 真实 SQLite 事件日志，只把 provider 换成剧本（昂贵边界）。
10k chunk 按每块 1ms 虚拟时钟推进，模拟一次约 10 秒的长回答；断言：
- 订阅者收到的 `text_delta` 帧数 < 500（合并在发布边界生效，不随 chunk 线性增长）；
- 拼起来的正文与 provider 输出逐字一致；
- 没有 `ChatStreamOverflow`、没有 `error` 事件。

改大 `CHUNKS` 前先想清楚：10k 已对应一次 10 秒长回答；再大只会放大虚拟时间，
不会多验证什么真实语义。溢出分支由 `test_chat_routes.py` 的有界队列用例覆盖。
"""

from __future__ import annotations

import queue
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from chat_harness import FakeChatClient, _loop, _text_result, _wait_turn  # noqa: E402

from prophex_gateway.models.chat import ChatSseEvent, ChatTextDeltaSse  # noqa: E402
from prophex_gateway.services.chat.live_stream import ChatLiveAttempt  # noqa: E402
from prophex_gateway.services.chat.session_store import ChatSessionStore  # noqa: E402
from prophex_gateway.services.chat.turn_bus import (  # noqa: E402
    ChatSseItem,
    ChatStreamOverflow,
)
from prophex_gateway.services.infra.storage import SQLiteStorage  # noqa: E402

CHUNKS = 10_000
MAX_FRAMES = 500
CHUNK_SECONDS = 0.001


class Clock:
    def __init__(self) -> None:
        self.value = 0.0

    def __call__(self) -> float:
        return self.value


def _live_factory(clock: Clock) -> Callable[[str], ChatLiveAttempt]:
    def create(turn_id: str) -> ChatLiveAttempt:
        return ChatLiveAttempt(turn_id=turn_id, flush_interval=0.05, now=clock)

    return create


def _drain(
    subscriber: queue.Queue[ChatSseItem | None | ChatStreamOverflow],
) -> tuple[list[ChatSseEvent], bool]:
    events: list[ChatSseEvent] = []
    overflowed = False
    while True:
        try:
            item = subscriber.get_nowait()
        except queue.Empty:
            return events, overflowed
        if isinstance(item, ChatStreamOverflow):
            overflowed = True
        elif isinstance(item, ChatSseItem):
            events.append(item.event)


def main() -> int:
    clock = Clock()
    chunks = [f"字{index}" for index in range(CHUNKS)]
    expected = "".join(chunks)

    def advance() -> None:
        clock.value += CHUNK_SECONDS

    client = FakeChatClient(
        [_text_result(expected)],
        text_chunks=[chunks],
        before_chunk=advance,
    )
    # Windows 上 SQLite 的 -wal/-shm 有时比连接晚一步释放；压测目录留给系统清理，
    # 不让清理失败掩盖断言结果。
    with tempfile.TemporaryDirectory(
        prefix="prophex-stress-", ignore_cleanup_errors=True
    ) as directory:
        storage = SQLiteStorage(Path(directory) / "prophex.db")
        storage.initialize()
        try:
            store = ChatSessionStore(storage)
            loop, registry, broker = _loop(store, client=client, live_factory=_live_factory(clock))
            session_id = store.create_session().session_id
            subscriber = broker.subscribe(session_id)

            loop.start_turn(session_id, content="压测", referenced_report_ids=[], language=None)
            _wait_turn(registry, session_id)
            events, overflowed = _drain(subscriber)
        finally:
            storage.close()

    text_events = [event for event in events if isinstance(event, ChatTextDeltaSse)]
    streamed = "".join(event.text for event in text_events)
    errors = [event for event in events if event.type == "error"]
    last_revision = text_events[-1].revision if text_events else 0

    print(f"chunks={CHUNKS} frames={len(text_events)} errors={len(errors)}")
    print(f"last_revision={last_revision} chars={len(streamed)}")

    failures: list[str] = []
    if overflowed:
        failures.append("订阅队列溢出")
    if len(text_events) >= MAX_FRAMES:
        failures.append(f"frame 数 {len(text_events)} >= {MAX_FRAMES}，合并没有生效")
    if streamed != expected:
        failures.append(f"正文不一致：收到 {len(streamed)} 字，期望 {len(expected)} 字")
    if last_revision != CHUNKS:
        failures.append(f"revision {last_revision} != chunk 数 {CHUNKS}")
    if errors:
        failures.append(f"出现 {len(errors)} 条 error 事件")

    for failure in failures:
        print(f"FAIL: {failure}")
    if failures:
        return 1
    print("stress_chat_stream: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
