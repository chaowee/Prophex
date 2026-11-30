"""图片附件：原图存储、去重、校验与孤儿清理。"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from pathlib import Path

import pytest

from prophex_gateway.models.chat import ChatAttachmentModel
from prophex_gateway.services.chat.attachments import (
    MAX_IMAGE_BYTES,
    AttachmentValidationError,
    ChatAttachmentNotFoundError,
    ChatAttachmentService,
    sniff_image,
    validate_image,
)
from prophex_gateway.services.chat.session_store import ChatSessionStore
from prophex_gateway.services.infra.storage import SQLiteStorage


def png_bytes(width: int = 100, height: int = 50) -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n"
        + b"\x00\x00\x00\rIHDR"
        + width.to_bytes(4, "big")
        + height.to_bytes(4, "big")
        + b"\x08\x02\x00\x00\x00"
        + b"\x00" * 16
    )


def jpeg_bytes(width: int = 120, height: int = 80) -> bytes:
    return (
        b"\xff\xd8\xff\xc0\x00\x11\x08"
        + height.to_bytes(2, "big")
        + width.to_bytes(2, "big")
        + b"\x03\x01\x11\x00\xff\xd9"
    )


def webp_bytes(width: int = 64, height: int = 32) -> bytes:
    payload = (
        b"\x00\x00\x00\x00" + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    )
    body = b"WEBP" + b"VP8X" + len(payload).to_bytes(4, "little") + payload
    return b"RIFF" + len(body).to_bytes(4, "little") + body


@pytest.fixture()
def storage(tmp_path: Path) -> Iterator[SQLiteStorage]:
    instance = SQLiteStorage(tmp_path / "prophex.db")
    instance.initialize()
    try:
        yield instance
    finally:
        instance.close()


@pytest.fixture()
def store(storage: SQLiteStorage) -> ChatSessionStore:
    return ChatSessionStore(storage)


@pytest.fixture()
def attachments(storage: SQLiteStorage, tmp_path: Path) -> ChatAttachmentService:
    return ChatAttachmentService(storage, tmp_path / "state")


def _count(storage: SQLiteStorage) -> int:
    with storage.read_connection() as conn:
        return int(conn.execute("SELECT COUNT(*) AS n FROM chat_attachments").fetchone()["n"])


def test_sniff_image_reads_png_jpeg_and_webp_dimensions() -> None:
    png = sniff_image(png_bytes(640, 480))
    assert png is not None and (png.mime, png.width, png.height) == ("image/png", 640, 480)
    jpeg = sniff_image(jpeg_bytes(800, 600))
    assert jpeg is not None and (jpeg.mime, jpeg.width, jpeg.height) == (
        "image/jpeg",
        800,
        600,
    )
    webp = sniff_image(webp_bytes(300, 200))
    assert webp is not None and (webp.mime, webp.width, webp.height) == (
        "image/webp",
        300,
        200,
    )


def test_create_stores_the_original_bytes_and_dedupes_by_sha(
    storage: SQLiteStorage,
    store: ChatSessionStore,
    attachments: ChatAttachmentService,
    tmp_path: Path,
) -> None:
    session_id = store.create_session().session_id
    data = png_bytes(640, 480)

    created = attachments.create(session_id, data, "shot.png")
    duplicate = attachments.create(session_id, data, "shot-again.png")

    assert duplicate.attachment_id == created.attachment_id
    assert _count(storage) == 1
    sha256 = hashlib.sha256(data).hexdigest()
    assert (tmp_path / "state" / "chat-attachments" / sha256[:2] / sha256).read_bytes() == data

    model, stored = attachments.read(created.attachment_id)
    assert stored == data, "磁盘上必须是原图，不能有第二份重编码"
    assert (model.mime, model.width, model.height, model.bytes, model.name) == (
        "image/png",
        640,
        480,
        len(data),
        "shot.png",
    )


def test_validation_rejects_non_images_oversize_and_huge_edges() -> None:
    with pytest.raises(AttachmentValidationError) as gif:
        validate_image(b"GIF89a" + b"\x00" * 32)
    assert gif.value.code == "unsupported_image_type"

    with pytest.raises(AttachmentValidationError) as huge:
        validate_image(png_bytes(9000, 10))
    assert huge.value.code == "image_dimensions_too_large"

    with pytest.raises(AttachmentValidationError) as too_big:
        validate_image(png_bytes() + b"\x00" * MAX_IMAGE_BYTES)
    assert too_big.value.code == "image_too_large"


def test_load_for_message_enforces_ownership_and_the_image_cap(
    store: ChatSessionStore, attachments: ChatAttachmentService
) -> None:
    first = store.create_session().session_id
    second = store.create_session().session_id
    created: list[ChatAttachmentModel] = [
        attachments.create(first, png_bytes(100 + index, 50), f"{index}.png") for index in range(5)
    ]

    loaded = attachments.load_for_message(
        first, [created[0].attachment_id, created[1].attachment_id]
    )
    assert [model.attachment_id for model, _ in loaded] == [
        created[0].attachment_id,
        created[1].attachment_id,
    ]

    with pytest.raises(ChatAttachmentNotFoundError):
        attachments.load_for_message(second, [created[0].attachment_id])

    with pytest.raises(AttachmentValidationError) as too_many:
        attachments.load_for_message(first, [model.attachment_id for model in created])
    assert too_many.value.code == "too_many_images"


def test_orphans_are_swept_but_attached_images_are_kept(
    store: ChatSessionStore, attachments: ChatAttachmentService
) -> None:
    session_id = store.create_session().session_id
    kept = attachments.create(session_id, png_bytes(200, 100), "kept.png")
    orphan = attachments.create(session_id, png_bytes(201, 100), "orphan.png")
    attachments.mark_message(session_id, [kept.attachment_id], "msg_1")

    assert attachments.sweep_orphans(max_age_seconds=-1) == 1

    with pytest.raises(ChatAttachmentNotFoundError):
        attachments.read(orphan.attachment_id)
    assert attachments.read(kept.attachment_id)[1] == png_bytes(200, 100)


def test_an_attachment_referenced_by_a_message_is_not_an_orphan(
    store: ChatSessionStore, attachments: ChatAttachmentService
) -> None:
    session_id = store.create_session().session_id
    attachment = attachments.create(session_id, png_bytes(), "kept.png")
    # 模拟 crash 在 user/message 已写、mark_message 之前的窗口。
    store.append_event(
        session_id,
        "user/message",
        {
            "message_id": "msg_1",
            "content": "看图",
            "attachments": [attachment.model_dump(mode="json")],
        },
    )

    assert attachments.sweep_orphans(max_age_seconds=-1) == 0
    assert attachments.read(attachment.attachment_id)[1] == png_bytes()


def test_shared_bytes_survive_until_the_last_session_reference_is_gone(
    storage: SQLiteStorage,
    store: ChatSessionStore,
    attachments: ChatAttachmentService,
    tmp_path: Path,
) -> None:
    first = store.create_session().session_id
    second = store.create_session().session_id
    data = png_bytes(320, 200)
    attachments.create(first, data, "one.png")
    second_attachment = attachments.create(second, data, "two.png")
    shas = attachments.session_shas(first)
    assert len(shas) == 1
    sha256 = hashlib.sha256(data).hexdigest()
    path = tmp_path / "state" / "chat-attachments" / sha256[:2] / sha256
    assert path.exists()

    storage.delete_chat_session(first)
    attachments.remove_unreferenced(shas)
    assert path.exists(), "另一个会话还引用同一张原图"
    assert attachments.read(second_attachment.attachment_id)[1] == data

    storage.delete_chat_session(second)
    attachments.remove_unreferenced(shas)
    assert not path.exists(), "最后一个引用消失后才删文件"


def test_unlink_failure_does_not_turn_a_committed_delete_into_an_error(
    storage: SQLiteStorage,
    store: ChatSessionStore,
    attachments: ChatAttachmentService,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_id = store.create_session().session_id
    data = png_bytes(120, 80)
    attachments.create(session_id, data, "locked.png")
    shas = attachments.session_shas(session_id)
    path = attachments._path(hashlib.sha256(data).hexdigest())
    storage.delete_chat_session(session_id)

    original_unlink = Path.unlink

    def fail_for_target(self: Path, missing_ok: bool = False) -> None:
        if self == path:
            raise OSError("file is locked")
        original_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", fail_for_target)

    # 行已经删掉；文件删不掉只能留下日志与孤儿文件，不能把删除接口变成 500。
    attachments.remove_unreferenced(shas)

    assert path.exists()
