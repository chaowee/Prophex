from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from datetime import datetime
from typing import Any, Callable, Iterable, cast

from pydantic import ValidationError

from prophex_gateway.contracts.generated import (
    ChartAssetKind,
    PriceScale,
)
from prophex_gateway.models.chart_objects import (
    MAX_ASSETS_PER_SYMBOL,
    ChartAssetCreateRequest,
    ChartAssetPayload,
    ChartAssetResponse,
    ChartAssetRestoreResponse,
    ChartAssetUpdateRequest,
    ChartToolPreferenceRequest,
    ChartToolPreferenceResponse,
)
from prophex_gateway.services.chart.chart_object_repository import ChartAssetRepository
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.protocols import StorageConnections

logger = logging.getLogger(__name__)


class ChartAssetService:
    """Public persistence boundary for human-approved chart assets."""

    def __init__(self, storage: StorageConnections, *, clock: Clock = SYSTEM_CLOCK) -> None:
        self._storage = storage
        self._repository = ChartAssetRepository(storage, clock=clock)
        self._on_asset_updated: Callable[[ChartAssetResponse], Any] | None = None
        self._on_asset_deleted: Callable[[str], Any] | None = None
        self._on_asset_restored: Callable[[str], int] | None = None

    def set_lifecycle_callbacks(
        self,
        *,
        on_updated: Callable[[ChartAssetResponse], Any] | None = None,
        on_deleted: Callable[[str], Any] | None = None,
        on_restored: Callable[[str], int] | None = None,
    ) -> None:
        """注册图层更新/删除/恢复后的同步钩子（用于本机图层触价提醒联动）。"""
        self._on_asset_updated = on_updated
        self._on_asset_deleted = on_deleted
        self._on_asset_restored = on_restored

    def _read_layer_view_payload(self) -> dict[str, Any]:
        try:
            with self._storage.read_connection() as connection:
                row = connection.execute(
                    "SELECT payload_json FROM ui_preferences WHERE preference_key = ?",
                    ("chart_layer_view",),
                ).fetchone()
        except sqlite3.OperationalError as exc:
            if "no such table" in str(exc):
                return {}
            raise
        if row is None:
            return {}
        try:
            payload = json.loads(str(row["payload_json"]))
        except (json.JSONDecodeError, TypeError, KeyError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def is_layers_globally_hidden(self) -> bool:
        """读取界面全局「隐藏图层」开关（`ui_preferences.chart_layer_view`）。"""
        return self._read_layer_view_payload().get("hidden") is True

    def current_price_scale(self) -> PriceScale:
        """读取界面主图 Y 轴当前刻度（线性 / 对数）。"""
        return "log" if self._read_layer_view_payload().get("yAxisMode") == "log" else "linear"

    def list_assets(
        self, symbol: str, *, include_deleted: bool = False
    ) -> list[ChartAssetResponse]:
        return self._valid_rows(
            self._repository.list_rows(symbol, include_deleted=include_deleted), self._to_model
        )

    def get_asset(
        self, asset_id: str, *, include_deleted: bool = False
    ) -> ChartAssetResponse | None:
        row = self._repository.get_row(asset_id, include_deleted=include_deleted)
        return self._to_model(row) if row is not None else None

    def create_asset(self, payload: ChartAssetCreateRequest) -> ChartAssetResponse:
        asset_id = payload.asset_id or str(uuid.uuid4())
        symbol = payload.symbol.upper()
        with self._storage.write_connection():
            existing = self._repository.get_row(asset_id, include_deleted=True)
            if existing is not None:
                resource = self._to_model(existing)
                requested = ChartAssetPayload(
                    kind=payload.kind,
                    anchors=payload.anchors,
                    style=payload.style,
                    note=payload.note,
                    visibility_mode=payload.visibility_mode,
                    visibility_timeframes=payload.visibility_timeframes,
                    visibility_start_at=payload.visibility_start_at,
                    visibility_end_at=payload.visibility_end_at,
                )
                if resource.deleted_at is not None or not _same_content(resource, requested):
                    raise ValueError("chart_asset_id_conflict")
                return resource
            if (
                len(self._repository.list_rows(symbol, include_deleted=False))
                >= MAX_ASSETS_PER_SYMBOL
            ):
                raise ValueError("chart_asset_limit_exceeded")
            return self._create_row(
                asset_id=asset_id,
                symbol=symbol,
                payload=ChartAssetPayload(
                    kind=payload.kind,
                    anchors=payload.anchors,
                    style=payload.style,
                    note=payload.note,
                    visibility_mode=payload.visibility_mode,
                    visibility_timeframes=payload.visibility_timeframes,
                    visibility_start_at=payload.visibility_start_at,
                    visibility_end_at=payload.visibility_end_at,
                ),
            )

    def update_asset(self, asset_id: str, payload: ChartAssetUpdateRequest) -> ChartAssetResponse:
        with self._storage.write_connection():
            row = self._repository.get_row(asset_id)
            if row is None:
                raise KeyError(asset_id)
            updated_payload = ChartAssetPayload(
                kind=payload.kind,
                anchors=payload.anchors,
                style=payload.style,
                note=payload.note,
                visibility_mode=payload.visibility_mode,
                visibility_timeframes=payload.visibility_timeframes,
                visibility_start_at=payload.visibility_start_at,
                visibility_end_at=payload.visibility_end_at,
            )
            updated = self._repository.update(
                asset_id=asset_id,
                payload_json=self._payload_json(updated_payload),
                visibility_start_at=payload.visibility_start_at.isoformat()
                if payload.visibility_start_at
                else None,
                visibility_end_at=payload.visibility_end_at.isoformat()
                if payload.visibility_end_at
                else None,
                expected_version=payload.version,
            )
            if not updated:
                raise ValueError("chart_asset_version_conflict")
            refreshed = self._repository.get_row(asset_id)
            if refreshed is None:
                raise RuntimeError("chart asset was not updated")
            model = self._to_model(refreshed)
        if self._on_asset_updated is not None:
            self._on_asset_updated(model)
        return model

    def delete_asset(self, asset_id: str) -> bool:
        deleted = self._repository.soft_delete(asset_id)
        if deleted and self._on_asset_deleted is not None:
            self._on_asset_deleted(asset_id)
        return deleted

    def restore_asset(self, asset_id: str) -> ChartAssetRestoreResponse | None:
        with self._storage.write_connection():
            existing = self._repository.get_row(asset_id, include_deleted=True)
            if existing is None or existing["deleted_at"] is None:
                return None
            symbol = str(existing["symbol"])
            if (
                len(self._repository.list_rows(symbol, include_deleted=False))
                >= MAX_ASSETS_PER_SYMBOL
            ):
                raise ValueError("chart_asset_limit_exceeded")
            if not self._repository.restore(asset_id):
                return None
            row = self._repository.get_row(asset_id)
            if row is None:
                return None
            model = self._to_model(row)
        restored_paused_alerts = (
            int(self._on_asset_restored(asset_id)) if self._on_asset_restored is not None else 0
        )
        return ChartAssetRestoreResponse.model_validate(
            {**model.model_dump(), "restored_paused_alerts": restored_paused_alerts}
        )

    def list_preferences(self) -> list[ChartToolPreferenceResponse]:
        return self._valid_rows(self._repository.list_preferences(), self._preference_to_model)

    def save_preference(
        self, tool: str, payload: ChartToolPreferenceRequest
    ) -> ChartToolPreferenceResponse:
        self._repository.upsert_preference(tool, json.dumps(payload.style, ensure_ascii=False))
        response = next((item for item in self.list_preferences() if item.tool == tool), None)
        if response is None:
            raise RuntimeError("chart tool preference was not persisted")
        return response

    def _create_row(
        self, *, asset_id: str, symbol: str, payload: ChartAssetPayload
    ) -> ChartAssetResponse:
        self._repository.create(
            asset_id=asset_id,
            symbol=symbol,
            payload_json=self._payload_json(payload),
            visibility_start_at=payload.visibility_start_at.isoformat()
            if payload.visibility_start_at
            else None,
            visibility_end_at=payload.visibility_end_at.isoformat()
            if payload.visibility_end_at
            else None,
        )
        row = self._repository.get_row(asset_id)
        if row is None:
            raise RuntimeError("chart asset was not persisted")
        return self._to_model(row)

    @staticmethod
    def _payload_json(payload: ChartAssetPayload) -> str:
        return json.dumps(
            payload.model_dump(
                mode="json",
                exclude={"visibility_start_at", "visibility_end_at"},
            ),
            ensure_ascii=False,
        )

    @staticmethod
    def _to_model(row: sqlite3.Row) -> ChartAssetResponse:
        payload = json.loads(str(row["payload_json"]))
        # 旧载荷还带着 origin/state 两个已退役的键；读路径按"忽略"处理，不要求改库。
        payload.pop("origin", None)
        payload.pop("state", None)
        if payload.get("visibility_mode") == "selected":
            payload["visibility_mode"] = "timeframe_restricted"
        deleted_at = row["deleted_at"] if "deleted_at" in row.keys() else None
        return ChartAssetResponse(
            asset_id=str(row["asset_id"]),
            symbol=str(row["symbol"]),
            created_at=datetime.fromisoformat(str(row["created_at"])),
            updated_at=datetime.fromisoformat(str(row["updated_at"])),
            deleted_at=datetime.fromisoformat(str(deleted_at)) if deleted_at else None,
            visibility_start_at=datetime.fromisoformat(str(row["visibility_start_at"]))
            if row["visibility_start_at"]
            else None,
            visibility_end_at=datetime.fromisoformat(str(row["visibility_end_at"]))
            if row["visibility_end_at"]
            else None,
            version=int(row["version"]),
            **payload,
        )

    @staticmethod
    def _preference_to_model(row: sqlite3.Row) -> ChartToolPreferenceResponse:
        return ChartToolPreferenceResponse(
            tool=cast("ChartAssetKind", str(row["tool"])),
            style=json.loads(str(row["style_json"])),
            updated_at=datetime.fromisoformat(str(row["updated_at"])),
        )

    @staticmethod
    def _valid_rows(
        rows: Iterable[sqlite3.Row], convert: Callable[[sqlite3.Row], Any]
    ) -> list[Any]:
        valid = []
        for row in rows:
            try:
                valid.append(convert(row))
            except (json.JSONDecodeError, TypeError, ValueError, ValidationError) as exc:
                names = set(row.keys())
                identity = {key: row[key] for key in ("asset_id", "tool") if key in names}
                logger.warning("Dropping an unreadable chart-asset row %s: %s", identity, exc)
                continue
        return valid


def _same_content(left: ChartAssetPayload, right: ChartAssetPayload) -> bool:
    fields = (
        "kind",
        "anchors",
        "style",
        "note",
        "visibility_mode",
        "visibility_timeframes",
        "visibility_start_at",
        "visibility_end_at",
    )
    return left.model_dump(mode="json", include=set(fields)) == right.model_dump(
        mode="json", include=set(fields)
    )
