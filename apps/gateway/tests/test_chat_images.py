"""图片进入消息与模型历史。

钉：用户消息只落元数据；视觉模型收到 `image_url` data URL（detail=high）；文本模型收到
明确占位；发送前校验归属与视觉能力，失败时 turn/user 消息都不创建；重试复用原附件。
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import cast

import pytest
from chat_harness import FakeChatClient, _loop, _text_result, _wait_turn
from test_chat_attachments import png_bytes

from prophex_gateway.models.chat import (
    ChatAttachmentModel,
    ChatUiUserMessage,
)
from prophex_gateway.services.chat.attachments import (
    AttachmentValidationError,
    ChatAttachmentService,
)
from prophex_gateway.services.chat.projection import build_model_projection, build_ui_projection
from prophex_gateway.services.chat.session_store import ChatEventRecord, ChatSessionStore
from prophex_gateway.services.infra.storage import SQLiteStorage


def _user_event(seq: int, attachments: list[ChatAttachmentModel]) -> ChatEventRecord:
    return ChatEventRecord(
        seq=seq,
        event_id=f"evt_{seq}",
        type="user/message",
        payload={
            "message_id": "msg_1",
            "content": "看这张图",
            "attachments": [attachment.model_dump(mode="json") for attachment in attachments],
        },
        created_at="2026-01-01T00:00:00+00:00",
    )


def _attachment(attachment_id: str = "att_1") -> ChatAttachmentModel:
    return ChatAttachmentModel(
        attachment_id=attachment_id,
        mime="image/png",
        width=640,
        height=480,
        bytes=1234,
        name="kline.png",
    )


@pytest.fixture()
def storage(tmp_path: Path) -> Iterator[SQLiteStorage]:
    instance = SQLiteStorage(tmp_path / "prophex.db")
    instance.initialize()
    try:
        yield instance
    finally:
        instance.close()


@pytest.fixture()
def attachments(storage: SQLiteStorage, tmp_path: Path) -> ChatAttachmentService:
    return ChatAttachmentService(storage, tmp_path / "state")


@pytest.fixture()
def store(storage: SQLiteStorage, attachments: ChatAttachmentService) -> ChatSessionStore:
    return ChatSessionStore(storage, attachment_data_urls=attachments.data_urls)


def test_ui_projection_carries_attachment_metadata() -> None:
    projection = build_ui_projection([_user_event(1, [_attachment()])])
    item = projection.items[0]
    assert isinstance(item, ChatUiUserMessage)
    assert item.attachments == [_attachment()]


def test_model_projection_sends_image_urls_only_to_vision_models() -> None:
    events = [_user_event(1, [_attachment()])]
    urls = {"att_1": "data:image/png;base64,AAAA"}

    vision = build_model_projection(events, supports_vision=True, attachment_data_urls=urls)
    content = vision[0]["content"]
    assert isinstance(content, list)
    assert content[0] == {"type": "text", "text": "看这张图"}
    assert content[1] == {
        "type": "image_url",
        "image_url": {"url": "data:image/png;base64,AAAA", "detail": "high"},
    }

    text_only = build_model_projection(events, supports_vision=False)
    assert isinstance(text_only[0]["content"], str)
    assert "当前模型不支持读图" in str(text_only[0]["content"])
    assert "看这张图" in str(text_only[0]["content"])


def test_model_projection_reports_a_missing_file_instead_of_dropping_it() -> None:
    messages = build_model_projection(
        [_user_event(1, [_attachment()])], supports_vision=True, attachment_data_urls={}
    )
    content = messages[0]["content"]
    assert isinstance(content, list)
    assert any("图片文件缺失" in str(part.get("text") or "") for part in content)
    assert not any(part.get("type") == "image_url" for part in content)


def test_turn_sends_original_bytes_and_marks_the_attachment_on_the_message(
    storage: SQLiteStorage, store: ChatSessionStore, attachments: ChatAttachmentService
) -> None:
    session_id = store.create_session().session_id
    data = png_bytes(640, 480)
    attachment = attachments.create(session_id, data, "kline.png")
    client = FakeChatClient([_text_result("看到了")])
    loop, registry, broker = _loop(store, client=client, attachment_service=attachments)

    turn_id = loop.start_turn(
        session_id,
        content="看这张图",
        referenced_report_ids=[],
        language=None,
        attachment_ids=[attachment.attachment_id],
    )
    _wait_turn(registry, session_id)

    assert turn_id
    messages = cast(list[dict[str, object]], client.calls[0]["messages"])
    user_message = messages[-1]
    content = user_message["content"]
    assert isinstance(content, list)
    image_part = next(part for part in content if part.get("type") == "image_url")
    assert image_part["image_url"]["url"].startswith("data:image/png;base64,")
    assert image_part["image_url"]["detail"] == "high"

    user_event = next(
        event for event in store.list_events(session_id) if event.type == "user/message"
    )
    assert user_event.payload["attachments"] == [attachment.model_dump(mode="json")]
    with storage.read_connection() as conn:
        row = conn.execute(
            "SELECT message_id FROM chat_attachments WHERE attachment_id = ?",
            (attachment.attachment_id,),
        ).fetchone()
    assert row["message_id"] == user_event.payload["message_id"]


def test_images_are_rejected_for_a_text_only_model_without_creating_a_turn(
    store: ChatSessionStore, attachments: ChatAttachmentService
) -> None:
    session_id = store.create_session(model="deepseek-v4-pro").session_id
    attachment = attachments.create(session_id, png_bytes(), "kline.png")
    client = FakeChatClient([_text_result("不该被调用")])
    loop, registry, _broker = _loop(store, client=client, attachment_service=attachments)

    with pytest.raises(AttachmentValidationError) as rejected:
        loop.start_turn(
            session_id,
            content="看图",
            referenced_report_ids=[],
            language=None,
            attachment_ids=[attachment.attachment_id],
        )

    assert rejected.value.code == "model_does_not_support_images"
    assert store.list_events(session_id) == []
    assert client.calls == []
    assert registry.get(session_id) is None


def test_retry_reuses_the_original_image(
    store: ChatSessionStore, attachments: ChatAttachmentService, storage: SQLiteStorage
) -> None:
    session_id = store.create_session().session_id
    attachment = attachments.create(session_id, png_bytes(), "kline.png")
    client = FakeChatClient([_text_result("第一次"), _text_result("重试后")])
    loop, registry, _broker = _loop(store, client=client, attachment_service=attachments)
    first_turn = loop.start_turn(
        session_id,
        content="看图",
        referenced_report_ids=[],
        language=None,
        attachment_ids=[attachment.attachment_id],
    )
    _wait_turn(registry, session_id)

    loop.start_retry(session_id, first_turn)
    _wait_turn(registry, session_id)

    second_messages = cast(list[dict[str, object]], client.calls[1]["messages"])
    assert isinstance(second_messages[-1]["content"], list)
    user_events = [event for event in store.list_events(session_id) if event.type == "user/message"]
    assert len(user_events) == 1, "重试不重复写用户消息"
    stored = cast(list[dict[str, object]], user_events[0].payload["attachments"])
    assert stored[0]["attachment_id"] == attachment.attachment_id
