"""Chat 图片附件：只存原图、按 sha256 寻址。

设计取舍：
- **不生成第二份规范化图/缩略图**：磁盘上只有用户给的那张原图；发送给模型也用原图。
  超限明确拒绝，让用户裁剪/压缩，不偷偷降采样（那会让模型看到的和用户以为的不同）。
- 字节按内容寻址放在 `state_dir/chat-attachments/<sha[:2]>/<sha>`；同一 sha 在多个
  会话/消息间共享一份文件，元数据按 `(session_id, sha256)` 去重。
- 服务端只做**头部解析**（PNG/JPEG/WebP 的宽高），不完整解码、不引入 Pillow。
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import logging
import os
import sqlite3
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import unquote
from uuid import uuid4

from prophex_gateway.contracts.generated import (
    CHAT_ATTACHMENT_MAX_BYTES,
    CHAT_ATTACHMENT_MAX_EDGE,
    CHAT_ATTACHMENT_MAX_PER_MESSAGE,
    CHAT_ATTACHMENT_MAX_TOTAL_BYTES,
)
from prophex_gateway.models.chat import ChatAttachmentModel
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.protocols import StorageConnections

MAX_IMAGE_BYTES = CHAT_ATTACHMENT_MAX_BYTES
MAX_IMAGES_PER_MESSAGE = CHAT_ATTACHMENT_MAX_PER_MESSAGE
MAX_TOTAL_IMAGE_BYTES = CHAT_ATTACHMENT_MAX_TOTAL_BYTES
MAX_IMAGE_EDGE = CHAT_ATTACHMENT_MAX_EDGE
ORPHAN_MAX_AGE_SECONDS = 24 * 60 * 60

logger = logging.getLogger(__name__)


class AttachmentValidationError(ValueError):
    """上传内容不合格：`code` 是语义键，路由按它从语言表取面向用户的句子。

    `message` 保留一句中文原话（日志与既有调用方）；HTTP 信封的文案由 localization 按错误码生成——
    文案单源在 `localization.py`，带参的句子由路由用 `params` 格式化。
    """

    def __init__(self, code: str, message: str, params: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        # 值是 Any 而不是 object：路由层按 `**params` 展开进 `resolve_error_message`，
        # 那里的显式参数（fallback 等）要求展开键与之兼容。
        self.params: dict[str, Any] = params or {}


class ChatAttachmentNotFoundError(KeyError):
    """附件行不存在（或属于别的会话）。"""


class ChatAttachmentFileMissingError(RuntimeError):
    """行还在、原图文件却不见了：如实报告，不拿空字节假装成功。"""


@dataclass(frozen=True)
class ImageHeader:
    mime: str
    width: int
    height: int


def _png_size(data: bytes) -> ImageHeader | None:
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    return ImageHeader(
        mime="image/png",
        width=int.from_bytes(data[16:20], "big"),
        height=int.from_bytes(data[20:24], "big"),
    )


_SOF_MARKERS = {
    0xC0,
    0xC1,
    0xC2,
    0xC3,
    0xC5,
    0xC6,
    0xC7,
    0xC9,
    0xCA,
    0xCB,
    0xCD,
    0xCE,
    0xCF,
}


def _jpeg_size(data: bytes) -> ImageHeader | None:
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        return None
    offset = 2
    while offset + 4 <= len(data):
        if data[offset] != 0xFF:
            offset += 1
            continue
        marker = data[offset + 1]
        if marker == 0xFF:
            offset += 1
            continue
        if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
            offset += 2
            continue
        length = int.from_bytes(data[offset + 2 : offset + 4], "big")
        if length < 2:
            return None
        if marker in _SOF_MARKERS:
            if offset + 9 > len(data):
                return None
            return ImageHeader(
                mime="image/jpeg",
                height=int.from_bytes(data[offset + 5 : offset + 7], "big"),
                width=int.from_bytes(data[offset + 7 : offset + 9], "big"),
            )
        offset += 2 + length
    return None


def _webp_size(data: bytes) -> ImageHeader | None:
    if len(data) < 30 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    chunk = data[12:16]
    if chunk == b"VP8X":
        return ImageHeader(
            mime="image/webp",
            width=int.from_bytes(data[24:27], "little") + 1,
            height=int.from_bytes(data[27:30], "little") + 1,
        )
    if chunk == b"VP8 " and data[23:26] == b"\x9d\x01\x2a":
        return ImageHeader(
            mime="image/webp",
            width=int.from_bytes(data[26:28], "little") & 0x3FFF,
            height=int.from_bytes(data[28:30], "little") & 0x3FFF,
        )
    if chunk == b"VP8L" and data[20] == 0x2F:
        bits = int.from_bytes(data[21:25], "little")
        return ImageHeader(
            mime="image/webp",
            width=(bits & 0x3FFF) + 1,
            height=((bits >> 14) & 0x3FFF) + 1,
        )
    return None


def sniff_image(data: bytes) -> ImageHeader | None:
    """按魔数识别 PNG/JPEG/WebP 并读宽高；不认识的格式返回 None，不猜。"""
    for reader in (_png_size, _jpeg_size, _webp_size):
        header = reader(data)
        if header is not None:
            return header
    return None


def validate_image(data: bytes) -> ImageHeader:
    if len(data) == 0:
        raise AttachmentValidationError("image_empty", "图片是空文件。")
    if len(data) > MAX_IMAGE_BYTES:
        raise AttachmentValidationError(
            "image_too_large",
            f"图片超过 {MAX_IMAGE_BYTES // (1024 * 1024)} MB；请裁剪或压缩后再发。",
            params={"max_mb": MAX_IMAGE_BYTES // (1024 * 1024)},
        )
    header = sniff_image(data)
    if header is None:
        raise AttachmentValidationError(
            "unsupported_image_type",
            "只支持 PNG、JPEG、WebP 图片；GIF、HEIC 等格式请先转换。",
        )
    if header.width <= 0 or header.height <= 0:
        raise AttachmentValidationError("invalid_image", "读不出图片尺寸，文件可能已损坏。")
    if max(header.width, header.height) > MAX_IMAGE_EDGE:
        raise AttachmentValidationError(
            "image_dimensions_too_large",
            f"图片长边超过 {MAX_IMAGE_EDGE}px；请缩小后再发。",
            params={"max_edge": MAX_IMAGE_EDGE},
        )
    return header


def _clean_filename(raw_name: str | None, mime: str) -> str:
    candidate = unquote(raw_name or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not candidate:
        extension = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}[mime]
        return f"image.{extension}"
    return candidate[:200]


def load_attachments_for_turn(
    service: ChatAttachmentService | None,
    session_id: str,
    attachment_ids: list[str],
    *,
    supports_vision: bool,
) -> list[ChatAttachmentModel]:
    """turn 启动前的附件门：归属/数量/总大小，再按模型能力决定收不收。

    在写 `turn/start` 与 `user/message` 之前调用；失败时 turn 不创建。"""
    if service is None:
        raise AttachmentValidationError("attachments_unavailable", "附件服务尚未启动，请稍后重试。")
    attachments = service.metadata_for(session_id, attachment_ids)
    if not supports_vision:
        raise AttachmentValidationError(
            "model_does_not_support_images",
            "当前模型不能读图；请切换到可读图的模型，或移除图片。",
        )
    return attachments


class ChatAttachmentService:
    def __init__(
        self,
        storage: StorageConnections,
        state_dir: Path,
        *,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._storage = storage
        self._root = state_dir / "chat-attachments"
        self._clock = clock

    # --- 对外 ---

    def create(self, session_id: str, data: bytes, filename: str | None) -> ChatAttachmentModel:
        header = validate_image(data)
        sha256 = hashlib.sha256(data).hexdigest()
        existing = self._get_by_sha(session_id, sha256)
        if existing is not None:
            with self._storage.write_connection():
                if not self._path(sha256).is_file():
                    self._write_bytes(sha256, data)
            return self._to_model(existing)
        self._write_bytes(sha256, data)
        attachment_id = f"att_{uuid4().hex[:12]}"
        created_at = self._clock.now_iso()
        try:
            with self._storage.write_connection() as conn:
                if not self._path(sha256).is_file():
                    self._write_bytes(sha256, data)
                conn.execute(
                    """
                    INSERT INTO chat_attachments
                        (attachment_id, session_id, sha256, mime, width, height, bytes, name,
                         message_id, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
                    """,
                    (
                        attachment_id,
                        session_id,
                        sha256,
                        header.mime,
                        header.width,
                        header.height,
                        len(data),
                        _clean_filename(filename, header.mime),
                        created_at,
                    ),
                )
                conn.commit()
        except sqlite3.IntegrityError:
            with self._storage.write_connection():
                existing = self._get_by_sha(session_id, sha256)
                if existing is not None:
                    if not self._path(sha256).is_file():
                        self._write_bytes(sha256, data)
                    return self._to_model(existing)
            self.remove_unreferenced([sha256])
            raise
        except sqlite3.Error:
            self.remove_unreferenced([sha256])
            raise
        return ChatAttachmentModel(
            attachment_id=attachment_id,
            mime=header.mime,
            width=header.width,
            height=header.height,
            bytes=len(data),
            name=_clean_filename(filename, header.mime),
        )

    def read(self, attachment_id: str) -> tuple[ChatAttachmentModel, bytes]:
        row = self._get(attachment_id)
        if row is None:
            raise ChatAttachmentNotFoundError(attachment_id)
        path = self._path(str(row["sha256"]))
        try:
            return self._to_model(row), path.read_bytes()
        except FileNotFoundError as exc:
            raise ChatAttachmentFileMissingError(attachment_id) from exc

    def metadata_for(self, session_id: str, attachment_ids: list[str]) -> list[ChatAttachmentModel]:
        """发送前校验归属/数量/总大小，只返回元数据（不读图片字节）。"""
        return [self._to_model(row) for row in self._rows_for_message(session_id, attachment_ids)]

    def load_for_message(
        self, session_id: str, attachment_ids: list[str]
    ) -> list[tuple[ChatAttachmentModel, bytes]]:
        """发送路径：校验归属/数量/总大小，按用户给定顺序返回原图。"""
        loaded: list[tuple[ChatAttachmentModel, bytes]] = []
        for row in self._rows_for_message(session_id, attachment_ids):
            attachment_id = str(row["attachment_id"])
            path = self._path(str(row["sha256"]))
            try:
                loaded.append((self._to_model(row), path.read_bytes()))
            except FileNotFoundError as exc:
                raise ChatAttachmentFileMissingError(attachment_id) from exc
        return loaded

    def data_urls(self, session_id: str, attachment_ids: list[str]) -> dict[str, str]:
        """模型历史的 data URL 映射；读不到的行/文件跳过，由投影写明确占位。"""
        urls: dict[str, str] = {}
        for attachment_id in dict.fromkeys(attachment_ids):
            row = self._get(attachment_id, session_id=session_id)
            if row is None:
                continue
            try:
                data = self._path(str(row["sha256"])).read_bytes()
            except FileNotFoundError:
                continue
            encoded = base64.b64encode(data).decode("ascii")
            urls[attachment_id] = f"data:{row['mime']};base64,{encoded}"
        return urls

    def mark_message(self, session_id: str, attachment_ids: list[str], message_id: str) -> None:
        if not attachment_ids:
            return
        with self._storage.write_connection() as conn:
            for attachment_id in dict.fromkeys(attachment_ids):
                conn.execute(
                    """
                    UPDATE chat_attachments SET message_id = ?
                    WHERE attachment_id = ? AND session_id = ?
                    """,
                    (message_id, attachment_id, session_id),
                )
            conn.commit()

    def session_shas(self, session_id: str) -> list[str]:
        with self._storage.read_connection() as conn:
            rows = conn.execute(
                "SELECT DISTINCT sha256 FROM chat_attachments WHERE session_id = ?",
                (session_id,),
            ).fetchall()
        return [str(row["sha256"]) for row in rows]

    def remove_unreferenced(self, shas: list[str]) -> None:
        unique_shas = list(dict.fromkeys(shas))
        if not unique_shas:
            return
        with self._storage.write_connection() as conn:
            for sha256 in unique_shas:
                row = conn.execute(
                    "SELECT COUNT(*) AS refs FROM chat_attachments WHERE sha256 = ?",
                    (sha256,),
                ).fetchone()
                if row is not None and int(row["refs"]) == 0:
                    path = self._path(sha256)
                    try:
                        path.unlink(missing_ok=True)
                    except OSError as exc:
                        logger.warning(
                            "Failed to remove unreferenced chat attachment file %s: %s",
                            path,
                            exc,
                        )

    def sweep_orphans(self, *, max_age_seconds: int = ORPHAN_MAX_AGE_SECONDS) -> int:
        """清掉从未挂到消息上、且超过 24h 的行与磁盘上的无引用孤儿文件。"""
        now_dt = self._clock.now()
        cutoff_dt = now_dt - timedelta(seconds=max_age_seconds)
        cutoff = cutoff_dt.isoformat()
        cutoff_ts = cutoff_dt.timestamp()
        with self._storage.write_connection() as conn:
            rows = conn.execute(
                """
                SELECT attachment_id, session_id, sha256 FROM chat_attachments
                WHERE message_id IS NULL AND created_at < ?
                """,
                (cutoff,),
            ).fetchall()
            orphans = [
                row
                for row in rows
                if conn.execute(
                    """
                    SELECT 1 FROM chat_events
                    WHERE session_id = ? AND instr(payload_json, ?) > 0
                    LIMIT 1
                    """,
                    (str(row["session_id"]), str(row["attachment_id"])),
                ).fetchone()
                is None
            ]
            if orphans:
                conn.executemany(
                    "DELETE FROM chat_attachments WHERE attachment_id = ?",
                    [(str(row["attachment_id"]),) for row in orphans],
                )
                conn.commit()
        if orphans:
            self.remove_unreferenced([str(row["sha256"]) for row in orphans])
        disk_swept = self._sweep_unreferenced_disk_files(cutoff_ts)
        return len(orphans) + disk_swept

    def _sweep_unreferenced_disk_files(self, cutoff_ts: float) -> int:
        if not self._root.is_dir():
            return 0
        candidates: list[str] = []
        try:
            subdirs = [entry for entry in self._root.iterdir() if entry.is_dir()]
        except OSError:
            return 0
        for subdir in subdirs:
            try:
                files = list(subdir.iterdir())
            except OSError:
                continue
            for file_path in files:
                try:
                    stat = file_path.stat()
                except OSError:
                    continue
                if stat.st_mtime >= cutoff_ts:
                    continue
                if file_path.name.startswith(".tmp-"):
                    with contextlib.suppress(OSError):
                        file_path.unlink(missing_ok=True)
                    continue
                if len(file_path.name) == 64:
                    candidates.append(file_path.name)
        if not candidates:
            return 0
        removed = 0
        with self._storage.write_connection() as conn:
            for sha256 in candidates:
                row = conn.execute(
                    "SELECT COUNT(*) AS refs FROM chat_attachments WHERE sha256 = ?",
                    (sha256,),
                ).fetchone()
                if row is not None and int(row["refs"]) == 0:
                    try:
                        self._path(sha256).unlink(missing_ok=True)
                        removed += 1
                    except OSError:
                        continue
        return removed

    # --- 内部 ---

    def _path(self, sha256: str) -> Path:
        return self._root / sha256[:2] / sha256

    def _write_bytes(self, sha256: str, data: bytes) -> None:
        path = self._path(sha256)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".tmp-{uuid4().hex}")
        temporary.write_bytes(data)
        os.replace(temporary, path)

    def _rows_for_message(self, session_id: str, attachment_ids: list[str]) -> list[sqlite3.Row]:
        unique_ids = list(dict.fromkeys(attachment_ids))
        if len(unique_ids) > MAX_IMAGES_PER_MESSAGE:
            raise AttachmentValidationError(
                "too_many_images",
                f"一条消息最多 {MAX_IMAGES_PER_MESSAGE} 张图片。",
                params={"max": MAX_IMAGES_PER_MESSAGE},
            )
        rows: list[sqlite3.Row] = []
        total = 0
        for attachment_id in unique_ids:
            row = self._get(attachment_id, session_id=session_id)
            if row is None:
                raise ChatAttachmentNotFoundError(attachment_id)
            total += int(row["bytes"])
            rows.append(row)
        if total > MAX_TOTAL_IMAGE_BYTES:
            raise AttachmentValidationError(
                "images_total_too_large",
                f"一条消息的图片合计不能超过 {MAX_TOTAL_IMAGE_BYTES // (1024 * 1024)} MB。",
                params={"max_mb": MAX_TOTAL_IMAGE_BYTES // (1024 * 1024)},
            )
        return rows

    def _get(self, attachment_id: str, *, session_id: str | None = None) -> sqlite3.Row | None:
        query = "SELECT * FROM chat_attachments WHERE attachment_id = ?"
        params: list[object] = [attachment_id]
        if session_id is not None:
            query += " AND session_id = ?"
            params.append(session_id)
        with self._storage.read_connection() as conn:
            row: sqlite3.Row | None = conn.execute(query, params).fetchone()
            return row

    def _get_by_sha(self, session_id: str, sha256: str) -> sqlite3.Row | None:
        with self._storage.read_connection() as conn:
            row: sqlite3.Row | None = conn.execute(
                """
                SELECT * FROM chat_attachments
                WHERE session_id = ? AND sha256 = ?
                """,
                (session_id, sha256),
            ).fetchone()
            return row

    @staticmethod
    def _to_model(row: sqlite3.Row) -> ChatAttachmentModel:
        return ChatAttachmentModel(
            attachment_id=str(row["attachment_id"]),
            mime=str(row["mime"]),
            width=int(row["width"]),
            height=int(row["height"]),
            bytes=int(row["bytes"]),
            name=str(row["name"]),
        )
