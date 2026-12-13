"""Chat 会话存储：追加事件日志、seq 分配、启动收口与投影缓存。

事件日志是唯一真源：模型历史与 UI 历史都从这里投影，删除会话硬删日志。
本模块不做任何 provider/HTTP 的事——turn 生命周期在 `agent_loop.py`，压缩在
`compaction.py`，投影的纯函数在 `projection.py`；它们通过这里读写事件，不在别处
直接摸存储。
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import TypeVar, get_args
from uuid import uuid4

from prophex_gateway._utils import utc_now_iso
from prophex_gateway.localization import normalize_output_language
from prophex_gateway.models.chat import (
    CHAT_EVENT_FORMAT_VERSION,
    ChatAttachmentModel,
    ChatEventType,
    ChatMessagesResponse,
    ChatSessionModel,
)
from prophex_gateway.services.chat.event_view import (
    ChatRetrySource,
    attachment_ids,
    retry_source_from_events,
    shadowed_event_seqs,
    superseded_user_message_seqs,
)
from prophex_gateway.services.chat.formatting import (
    TOOL_OUTCOME_UNKNOWN_CONTENT as TOOL_OUTCOME_UNKNOWN_CONTENT,
)
from prophex_gateway.services.chat.formatting import (
    summarize_arguments as summarize_arguments,
)
from prophex_gateway.services.chat.projection import build_model_projection, build_ui_projection
from prophex_gateway.services.chat.turn_recovery import append_interrupted_tool_results
from prophex_gateway.services.infra.protocols import StorageBackend

_TITLE_MAX_CHARS = 30
_SESSION_PAGE_SIZE = 200
MAX_CACHED_SESSIONS = 16
_CacheValueT = TypeVar("_CacheValueT")
#: 写侧事件类型门（与 `ChatEventType` 同源）：拼错的事件类型不能静默进日志。
_EVENT_TYPES = frozenset(get_args(ChatEventType))


def _clone_model_messages(messages: list[dict[str, object]]) -> list[dict[str, object]]:
    """浅克隆消息列表及顶层字典，避免对含数 MB 不可变 Base64 data URL 的多模态消息执行 deepcopy。"""
    cloned: list[dict[str, object]] = []
    for msg in messages:
        copied = dict(msg)
        content = copied.get("content")
        if isinstance(content, list):
            copied["content"] = [dict(part) if isinstance(part, dict) else part for part in content]
        tool_calls = copied.get("tool_calls")
        if isinstance(tool_calls, list):
            copied["tool_calls"] = [dict(tc) if isinstance(tc, dict) else tc for tc in tool_calls]
        cloned.append(copied)
    return cloned


def _lru_get(cache: OrderedDict[str, _CacheValueT], key: str) -> _CacheValueT | None:
    value = cache.get(key)
    if value is not None:
        cache.move_to_end(key)
    return value


def _lru_put(
    cache: OrderedDict[str, _CacheValueT],
    key: str,
    value: _CacheValueT,
    *,
    max_entries: int,
) -> None:
    cache[key] = value
    cache.move_to_end(key)
    while len(cache) > max_entries:
        cache.popitem(last=False)


def _json_default(value: object) -> object:
    """事件落库的兜底：工具 meta 里混进 `datetime` 时给 ISO，不让整个 turn 炸在写日志这一步。"""
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


class ChatEventFormatUnsupported(RuntimeError):
    """事件日志来自更高版本：读侧必须失败关闭，不能把未知 payload 当空事件跳过。"""

    def __init__(self, *, session_id: str, seq: int, version: int) -> None:
        self.session_id = session_id
        self.seq = seq
        self.version = version
        super().__init__(
            f"chat event format v{version} (session {session_id} seq {seq}) is newer than "
            f"supported v{CHAT_EVENT_FORMAT_VERSION}"
        )


class ChatEventUnknownType(RuntimeError):
    """读到一个当前构建不认识的持久事件类型，且写入方没有标 `ignorable`。

    失败关闭：把未知事件当空事件跳过，会让会话静默丢掉一段历史（甚至是唯一的事实）。"""

    def __init__(self, *, session_id: str, seq: int, event_type: str) -> None:
        self.session_id = session_id
        self.seq = seq
        self.event_type = event_type
        super().__init__(f"unknown chat event type {event_type!r} (session {session_id} seq {seq})")


class ChatTurnNotFoundError(LookupError):
    """重试目标 turn 不存在。"""


class ChatTurnNotLatestError(RuntimeError):
    """只允许重试当前最后一条 turn：旧 turn 之后已有新问题，重试会打乱历史顺序。"""


class ChatTurnNotRetryableError(RuntimeError):
    """目标 turn 及其重试链上找不到用户消息，没有可复用的输入。"""


@dataclass(frozen=True)
class ChatEventRecord:
    """一条已落库的事件；`payload` 是反序列化后的 dict。

    `payload_ok=False` 表示 payload 读不出来（库损坏的行）：两类投影都整行跳过——
    把它渲染成"空消息"是编造一个没有发生过的事件。"""

    seq: int
    event_id: str
    type: str
    payload: dict[str, object]
    created_at: str
    payload_ok: bool = True
    format_version: int = CHAT_EVENT_FORMAT_VERSION
    ignorable: bool = False


def generate_session_title(content: str | None) -> str:
    """首条用户消息 → 标题：多余空白折叠、截 30 字；没有可用正文就保持未命名。

    标题是**用户内容**，不是界面文案：未命名存空串（展示面的默认名由界面按语言渲染，
    见 `models.ChatSessionModel.title`）。"""
    collapsed = re.sub(r"\s+", " ", content or "").strip()
    return collapsed[:_TITLE_MAX_CHARS]


AttachmentDataUrlLoader = Callable[[str, list[str]], dict[str, str]]


class ChatSessionStore:
    def __init__(
        self,
        storage: StorageBackend,
        *,
        attachment_data_urls: AttachmentDataUrlLoader | None = None,
        max_cached_sessions: int = MAX_CACHED_SESSIONS,
    ) -> None:
        self._storage = storage
        self._attachment_data_urls = attachment_data_urls
        self._max_cached_sessions = max(1, max_cached_sessions)
        self._append_lock = threading.Lock()
        self._projection_lock = threading.Lock()
        self._delete_epoch = 0
        self._events_cache: OrderedDict[str, list[ChatEventRecord]] = OrderedDict()
        self._attachment_url_cache: OrderedDict[str, dict[str, str]] = OrderedDict()
        self._ui_cache: OrderedDict[str, tuple[int, str | None, ChatMessagesResponse]] = (
            OrderedDict()
        )
        self._model_cache: OrderedDict[
            str, tuple[int, bool, bool, str, list[dict[str, object]]]
        ] = OrderedDict()

    # --- 会话 CRUD ---

    def create_session(
        self,
        *,
        title: str | None = None,
        session_id: str | None = None,
        model: str = "deepseek-flash",
        web_enabled: bool = False,
        apply_existing: bool = False,
    ) -> ChatSessionModel:
        """创建会话；客户端预分配 ID 时同一 ID 是幂等重试。

        `model` 必须是具体模型（服务端在请求省略时填 Chat 全局模型）。
        - `session_id` 为空：沿用服务端生成。
        - 已存在：不覆盖 title；`apply_existing` 为真时把请求里的 model/web 写回，
          否则原样返回（重试不重复建行、不意外顶高 updated_at）。
        """
        if session_id is not None:
            existing = self.get_session(session_id)
            if existing is not None:
                if not apply_existing:
                    return existing
                updated = existing.model_copy(update={"model": model, "web_enabled": web_enabled})
                return self.save_session(updated)
        now = utc_now_iso()
        cleaned = (title or "").strip()
        record = ChatSessionModel(
            session_id=session_id or f"chat_{uuid4().hex[:12]}",
            title=cleaned,
            model=model,
            web_enabled=web_enabled,
            created_at=now,
            updated_at=now,
        )
        self._storage.upsert_chat_session(
            session_id=record.session_id,
            title=record.title,
            model=record.model,
            web_enabled=record.web_enabled,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )
        return record

    def get_session(self, session_id: str) -> ChatSessionModel | None:
        row = self._storage.get_chat_session(session_id)
        return None if row is None else self._session_from_row(row)

    def list_sessions(self, *, limit: int, offset: int) -> list[ChatSessionModel]:
        return [
            self._session_from_row(row)
            for row in self._storage.list_chat_sessions(limit=limit, offset=offset)
        ]

    def count_sessions(self) -> int:
        return self._storage.count_chat_sessions()

    def save_session(self, record: ChatSessionModel) -> ChatSessionModel:
        """整体写回：读改写由调用方完成（PATCH 的字段级语义在路由层），这里统一盖 `updated_at`。"""
        saved = record.model_copy(update={"updated_at": utc_now_iso()})
        self._storage.upsert_chat_session(
            session_id=saved.session_id,
            title=saved.title,
            model=saved.model,
            web_enabled=saved.web_enabled,
            created_at=saved.created_at,
            updated_at=saved.updated_at,
        )
        return saved

    def delete_session(self, session_id: str) -> bool:
        """硬删会话与全部事件；会话不存在返回 False（幂等删除的判据给路由用）。"""
        if self._storage.get_chat_session(session_id) is None:
            return False
        self._storage.delete_chat_session(session_id)
        with self._projection_lock:
            self._delete_epoch += 1
            self._events_cache.pop(session_id, None)
            self._attachment_url_cache.pop(session_id, None)
            self._ui_cache.pop(session_id, None)
            self._model_cache.pop(session_id, None)
        return True

    # --- 事件追加 ---

    def append_event(
        self,
        session_id: str,
        event_type: str,
        payload: dict[str, object],
        *,
        ignorable: bool = False,
    ) -> int:
        """追加任意事件，返回分配到的 `seq`。会话不存在（并发删除）时抛 `IntegrityError`。"""
        if event_type not in _EVENT_TYPES:
            raise ValueError(f"unknown chat event type: {event_type}")
        with self._append_lock:
            next_seq = self._storage.max_chat_event_seq(session_id) + 1
            self._storage.append_chat_event(
                session_id=session_id,
                seq=next_seq,
                event_id=f"evt_{uuid4().hex[:12]}",
                event_type=event_type,
                payload_json=json.dumps(payload, ensure_ascii=False, default=_json_default),
                created_at=utc_now_iso(),
                format_version=CHAT_EVENT_FORMAT_VERSION,
                ignorable=1 if ignorable else 0,
            )
        return next_seq

    def append_user_message(
        self,
        session_id: str,
        *,
        content: str,
        referenced_report_ids: list[str],
        language: str | None,
        supersedes_message_id: str | None = None,
        attachments: list[ChatAttachmentModel] | None = None,
    ) -> tuple[int, str]:
        """追加 `user/message` 并顺手处理自动标题：日志里这是**第一条**用户消息、且会话
        还挂着默认标题时，用这条消息生成标题（设计 §4.1）。返回 `(seq, message_id)`。

        自动标题只认默认标题这个标记：用户 PATCH 改过的名字不会被后续消息覆盖。
        `supersedes_message_id` 用于编辑重发：新消息替换旧消息，日志保留两份。"""
        message_id = f"msg_{uuid4().hex[:12]}"
        payload: dict[str, object] = {
            "message_id": message_id,
            "content": content,
            "referenced_report_ids": list(referenced_report_ids),
            "language": language,
        }
        if supersedes_message_id is not None:
            payload["supersedes_message_id"] = supersedes_message_id
        if attachments:
            payload["attachments"] = [
                attachment.model_dump(mode="json") for attachment in attachments
            ]
        seq = self.append_event(session_id, "user/message", payload)
        session = self.get_session(session_id)
        # 未命名期间任何一条带正文的用户消息都补标题：首条可能是空消息（纯附件），
        # 若只认第一条，空首条会把标题机会烧掉、会话永远无名。
        if session is not None and not session.title and (content or "").strip():
            self.save_session(session.model_copy(update={"title": generate_session_title(content)}))
        return seq, message_id

    # --- 读取与恢复 ---

    def list_events(self, session_id: str, *, after_seq: int = 0) -> list[ChatEventRecord]:
        if after_seq > 0:
            return [
                self._event_from_row(row, session_id=session_id)
                for row in self._storage.list_chat_events(session_id, after_seq)
            ]
        with self._projection_lock:
            epoch = self._delete_epoch
            cached = _lru_get(self._events_cache, session_id)
            prefix = list(cached) if cached is not None else []
        last_cached_seq = prefix[-1].seq if prefix else 0
        delta_rows = self._storage.list_chat_events(session_id, last_cached_seq)
        if not delta_rows and prefix:
            return prefix
        delta = [self._event_from_row(row, session_id=session_id) for row in delta_rows]
        combined = prefix + delta
        if combined:
            with self._projection_lock:
                if self._delete_epoch == epoch:
                    _lru_put(
                        self._events_cache,
                        session_id,
                        list(combined),
                        max_entries=self._max_cached_sessions,
                    )
        return combined

    def retry_source(self, session_id: str, turn_id: str) -> ChatRetrySource:
        """解析一次重试的输入：只允许最后一条 turn，沿 `retry_of_turn_id` 找回用户消息。

        不复制 `user/message` / `reference/report` 事件：原问题与引用上下文只存在一份，
        新 turn 只追加 `turn/start{retry_of_turn_id}` 与新的回答。"""
        events = self.list_events(session_id)
        turn_ids = [
            str(event.payload.get("turn_id") or "")
            for event in events
            if event.type == "turn/start" and event.payload_ok
        ]
        if turn_id not in turn_ids:
            raise ChatTurnNotFoundError(turn_id)
        if not turn_ids or turn_ids[-1] != turn_id:
            raise ChatTurnNotLatestError(turn_id)
        source = retry_source_from_events(events, turn_id)
        if source is None:
            raise ChatTurnNotRetryableError(turn_id)
        return source

    def assert_supported_format(self, session_id: str | None = None) -> None:
        """格式门：库（或指定会话）里有更高版本或当前不认识的必需事件时拒绝读写。

        未知类型只有写入方显式标了 `ignorable=1` 才允许跳过；否则失败关闭。"""
        version = self._storage.max_chat_event_format_version(session_id)
        if version > CHAT_EVENT_FORMAT_VERSION:
            raise ChatEventFormatUnsupported(session_id=session_id or "", seq=0, version=version)
        if session_id is None:
            unknown_finder = getattr(self._storage, "find_unknown_chat_event", None)
            if callable(unknown_finder):
                unknown = unknown_finder(tuple(sorted(_EVENT_TYPES)))
                if unknown is not None:
                    bad_sid, bad_seq, bad_type = unknown
                    raise ChatEventUnknownType(session_id=bad_sid, seq=bad_seq, event_type=bad_type)
            return
        for row in self._storage.list_chat_event_types(session_id):
            ignorable = bool(row["ignorable"]) if "ignorable" in row.keys() else False
            event_type = str(row["type"])
            if event_type not in _EVENT_TYPES and not ignorable:
                raise ChatEventUnknownType(
                    session_id=session_id, seq=int(row["seq"]), event_type=event_type
                )

    def open_turn_seq(self, session_id: str) -> int | None:
        """未闭合 turn（有 turn/start 无 turn/end）的起始 seq；健康态返回 None。"""
        rows = self._storage.list_chat_event_types(session_id)
        self._assert_rows_format(rows, session_id=session_id)
        return self._scan_open_turn([(int(row["seq"]), str(row["type"])) for row in rows])

    def open_turn_id(self, session_id: str) -> str | None:
        seq = self.open_turn_seq(session_id)
        if seq is None:
            return None
        row = self._storage.get_chat_event(session_id, seq)
        if row is None:
            return None
        self._assert_rows_format([row], session_id=session_id)
        try:
            payload = json.loads(str(row["payload_json"]))
        except json.JSONDecodeError:
            return None
        return str(payload.get("turn_id") or "") if isinstance(payload, dict) else None

    def close_open_turn(self, session_id: str) -> str | None:
        """运行期兜底：worker 异常死亡留下的未闭合 turn 在下次 start 前收口。

        启动时 `close_interrupted_turns` 扫全库；这个方法是同一语义的按会话版本，
        处理“进程还在、某个 turn 线程已经死了”的情况。返回被收口的 turn_id。
        """
        if self.open_turn_seq(session_id) is None:
            return None
        turn_id = self.open_turn_id(session_id) or ""
        append_interrupted_tool_results(self, session_id, turn_id)
        self.append_event(
            session_id,
            "turn/end",
            {
                "turn_id": turn_id,
                "status": "interrupted",
                # 文案由投影按当前语言渲染（`projection._turn_end_message`）。
                "error": {"code": "turn_interrupted_recovered"},
            },
        )
        return turn_id

    def close_interrupted_turns(self) -> list[tuple[str, str]]:
        """启动收口（设计 §4.2）：进程崩溃时没有 `turn/end` 的 turn 补一条
        `status="interrupted"`，不自动重跑。返回 `[(session_id, turn_id)]` 供调用方记日志。

        通过单条 SQL 直接筛出存在未闭合 turn 的会话，避免正常冷启动遍历全部历史会话。"""
        closed: list[tuple[str, str]] = []
        open_sessions_reader = getattr(self._storage, "list_open_turn_session_ids", None)
        if callable(open_sessions_reader):
            session_ids = list(open_sessions_reader())
        else:
            session_ids = []
            offset = 0
            while True:
                page = self.list_sessions(limit=_SESSION_PAGE_SIZE, offset=offset)
                session_ids.extend(session.session_id for session in page)
                if len(page) < _SESSION_PAGE_SIZE:
                    break
                offset += _SESSION_PAGE_SIZE
        for session_id in session_ids:
            rows = self._storage.list_chat_event_types(session_id)
            self._assert_rows_format(rows, session_id=session_id)
            headers = [(int(row["seq"]), str(row["type"])) for row in rows]
            open_seq = self._scan_open_turn(headers)
            if open_seq is None:
                continue
            row = self._storage.get_chat_event(session_id, open_seq)
            if row is not None:
                self._assert_rows_format([row], session_id=session_id)
            turn_id = ""
            if row is not None:
                try:
                    payload = json.loads(str(row["payload_json"]))
                except json.JSONDecodeError:
                    payload = {}
                if isinstance(payload, dict):
                    turn_id = str(payload.get("turn_id") or "")
            append_interrupted_tool_results(self, session_id, turn_id)
            self.append_event(
                session_id,
                "turn/end",
                {
                    "turn_id": turn_id,
                    "status": "interrupted",
                    # 文案由投影按当前语言渲染（`projection._turn_end_message`）。
                    "error": {"code": "turn_interrupted_process_exit"},
                },
            )
            closed.append((session_id, turn_id))
        return closed

    # --- 投影（纯函数在 projection.py；这里只做缓存）---

    def project_ui_messages(
        self, session_id: str, *, language: str | None = None
    ) -> ChatMessagesResponse:
        """UI 历史投影；按 (日志最大 seq, 语言) 有界 LRU 缓存，事件追加走增量事件拉取。"""
        last_seq = self._storage.max_chat_event_seq(session_id)
        with self._projection_lock:
            delete_epoch = self._delete_epoch
            cached = _lru_get(self._ui_cache, session_id)
            if cached is not None and cached[0] == last_seq and cached[1] == language:
                return cached[2].model_copy(deep=True)
        events = self.list_events(session_id)
        effective_seq = events[-1].seq if events else last_seq
        response = build_ui_projection(events, language=language)
        with self._projection_lock:
            if self._delete_epoch == delete_epoch:
                _lru_put(
                    self._ui_cache,
                    session_id,
                    (effective_seq, language, response.model_copy(deep=True)),
                    max_entries=self._max_cached_sessions,
                )
        return response

    def attachment_data_urls_for_events(
        self,
        session_id: str,
        events: Sequence[ChatEventRecord],
        *,
        supports_vision: bool,
        prune_cache: bool = False,
    ) -> dict[str, str]:
        """读取事件窗口内仍有效用户消息的图片 data URL；`prune_cache=True` 时裁剪被摘要/编辑遮挡的旧图缓存。"""
        if not supports_vision or self._attachment_data_urls is None:
            return {}
        ids = _user_attachment_ids(events)
        if not ids:
            if prune_cache:
                with self._projection_lock:
                    self._attachment_url_cache.pop(session_id, None)
            return {}
        with self._projection_lock:
            delete_epoch = self._delete_epoch
            existing_urls = _lru_get(self._attachment_url_cache, session_id)
            cached_urls = dict(existing_urls) if existing_urls is not None else {}
        missing_ids = [item for item in ids if item not in cached_urls]
        if missing_ids:
            cached_urls.update(self._attachment_data_urls(session_id, missing_ids))
        active_urls = {item: cached_urls[item] for item in ids if item in cached_urls}
        if prune_cache or missing_ids:
            stored = dict(active_urls) if prune_cache else dict(cached_urls)
            with self._projection_lock:
                if self._delete_epoch == delete_epoch:
                    _lru_put(
                        self._attachment_url_cache,
                        session_id,
                        stored,
                        max_entries=self._max_cached_sessions,
                    )
        return active_urls

    def project_model_history(
        self,
        session_id: str,
        *,
        supports_vision: bool = False,
        thinking_enabled: bool = False,
        language: str | None = None,
    ) -> list[dict[str, object]]:
        """provider 消息投影；按 (最大 seq, 视觉能力, 思考开关, 语言) 有界 LRU 缓存，避免 Base64 无限常驻。"""
        lang_key = normalize_output_language(language)
        last_seq = self._storage.max_chat_event_seq(session_id)
        with self._projection_lock:
            delete_epoch = self._delete_epoch
            cached = _lru_get(self._model_cache, session_id)
            if (
                cached is not None
                and cached[0] == last_seq
                and cached[1] == supports_vision
                and cached[2] == thinking_enabled
                and cached[3] == lang_key
            ):
                return _clone_model_messages(cached[4])
        events = self.list_events(session_id)
        effective_seq = events[-1].seq if events else last_seq
        attachment_data_urls = self.attachment_data_urls_for_events(
            session_id,
            events,
            supports_vision=supports_vision,
            prune_cache=True,
        )
        messages = build_model_projection(
            events,
            supports_vision=supports_vision,
            attachment_data_urls=attachment_data_urls,
            thinking_enabled=thinking_enabled,
            language=lang_key,
        )
        with self._projection_lock:
            if self._delete_epoch == delete_epoch:
                _lru_put(
                    self._model_cache,
                    session_id,
                    (
                        effective_seq,
                        supports_vision,
                        thinking_enabled,
                        lang_key,
                        _clone_model_messages(messages),
                    ),
                    max_entries=self._max_cached_sessions,
                )
        return messages

    # --- 内部 ---

    @staticmethod
    def _assert_rows_format(rows: list[sqlite3.Row], *, session_id: str) -> None:
        for row in rows:
            version = int(row["format_version"]) if "format_version" in row.keys() else 1
            if version > CHAT_EVENT_FORMAT_VERSION:
                raise ChatEventFormatUnsupported(
                    session_id=session_id, seq=int(row["seq"]), version=version
                )
            ignorable = bool(row["ignorable"]) if "ignorable" in row.keys() else False
            event_type = str(row["type"])
            if event_type not in _EVENT_TYPES and not ignorable:
                raise ChatEventUnknownType(
                    session_id=session_id, seq=int(row["seq"]), event_type=event_type
                )

    @staticmethod
    def _scan_open_turn(headers: list[tuple[int, str]]) -> int | None:
        open_seq: int | None = None
        for seq, event_type in headers:
            if event_type == "turn/start":
                # 正常每会话至多一个未闭合 turn；若真有两个（坏日志），认最后一个——
                # 收口与 active 判断都以"最后声明"为准。
                open_seq = seq
            elif event_type == "turn/end":
                open_seq = None
        return open_seq

    @staticmethod
    def _session_from_row(row: sqlite3.Row) -> ChatSessionModel:
        return ChatSessionModel(
            session_id=str(row["session_id"]),
            title=str(row["title"]),
            model=str(row["model"] or ""),
            web_enabled=bool(row["web_enabled"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    def _event_from_row(self, row: sqlite3.Row, *, session_id: str) -> ChatEventRecord:
        seq = int(row["seq"])
        format_version = (
            int(row["format_version"])
            if "format_version" in row.keys()
            else CHAT_EVENT_FORMAT_VERSION
        )
        if format_version > CHAT_EVENT_FORMAT_VERSION:
            raise ChatEventFormatUnsupported(session_id=session_id, seq=seq, version=format_version)
        ignorable = bool(row["ignorable"]) if "ignorable" in row.keys() else False
        event_type = str(row["type"])
        if event_type not in _EVENT_TYPES and not ignorable:
            raise ChatEventUnknownType(session_id=session_id, seq=seq, event_type=event_type)
        try:
            payload = json.loads(str(row["payload_json"]))
        except json.JSONDecodeError:
            # chat_events 的 payload 全部由本进程 json.dumps 写入；走到这里只有库损坏
            # （quick_check 挡在启动前）。标记 payload_ok=False 让投影整行跳过，
            # 不让一行坏行炸掉整个会话，也不把它渲染成"空消息"。
            return ChatEventRecord(
                seq=seq,
                event_id=str(row["event_id"]),
                type=event_type,
                payload={},
                created_at=str(row["created_at"]),
                payload_ok=False,
                format_version=format_version,
                ignorable=ignorable,
            )
        return ChatEventRecord(
            seq=seq,
            event_id=str(row["event_id"]),
            type=event_type,
            payload=payload if isinstance(payload, dict) else {},
            created_at=str(row["created_at"]),
            payload_ok=isinstance(payload, dict),
            format_version=format_version,
            ignorable=ignorable,
        )


def _user_attachment_ids(events: Sequence[ChatEventRecord]) -> list[str]:
    shadowed = shadowed_event_seqs(events)
    superseded_users = superseded_user_message_seqs(events)
    ids: list[str] = []
    for event in events:
        if (
            event.type == "user/message"
            and event.payload_ok
            and event.seq not in shadowed
            and event.seq not in superseded_users
        ):
            ids.extend(attachment_ids(event.payload))
    return list(dict.fromkeys(ids))
