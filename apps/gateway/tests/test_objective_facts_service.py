from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

from _canvas_prompt_sample import _snapshot

from prophex_gateway.services.technical.objective_facts_service import (
    ObjectiveFactsService,
    facts_for_snapshot,
)


def test_facts_are_three_profile_levels_and_nine_signals() -> None:
    facts = facts_for_snapshot(_snapshot(), data_source="live")

    assert facts.timeframe == "1d"
    assert facts.data_source == "live"
    assert facts.as_of is not None
    assert {level.kind for level in facts.levels} == {"poc", "vah", "val"}
    assert len(facts.candle_signals) == 9
    assert {signal["direction"] for signal in facts.candle_signals} <= {"up", "down", "none"}


def test_the_same_snapshot_and_source_are_cached() -> None:
    service = ObjectiveFactsService(cast(Any, SimpleNamespace()))
    snapshot = _snapshot()

    first = service.for_snapshot(snapshot, data_source="live")
    again = service.for_snapshot(snapshot, data_source="live")

    assert again is first


def test_cached_and_live_are_different_facts() -> None:
    service = ObjectiveFactsService(cast(Any, SimpleNamespace()))
    snapshot = _snapshot()

    live = service.for_snapshot(snapshot, data_source="live")
    cached = service.for_snapshot(snapshot, data_source="cached")

    assert live is not cached
    assert live.data_source != cached.data_source


def test_read_many_names_the_lane_it_cannot_read() -> None:
    class Provider:
        def build_fact_snapshot(self, symbol: str, *, timeframe: str) -> Any:
            if timeframe == "4h":
                raise ValueError("market_unavailable")
            return SimpleNamespace(
                snapshot=_snapshot().model_copy(update={"timeframe": timeframe}),
                data_source="cached",
                refreshed_at=None,
            )

    service = ObjectiveFactsService(Provider())
    items, unavailable = service.read_many("BTCUSDT", ["1h", "4h", "1d"])

    assert [item.timeframe for item in items] == ["1h", "1d"]
    assert [item.data_source for item in items] == ["cached", "cached"]
    assert unavailable == ["4h"]


def test_different_window_length_with_same_last_bar_does_not_collide_in_cache() -> None:
    """末根相同但补数后窗口根数变长时，不得命中残缺旧缓存。"""
    from datetime import timedelta

    service = ObjectiveFactsService(cast(Any, SimpleNamespace()))
    partial = _snapshot()
    earlier = partial.candles[0].model_copy(
        update={"ts": partial.candles[0].ts - timedelta(days=1), "close": "80", "low": "78"}
    )
    full = partial.model_copy(update={"candles": [earlier, *partial.candles]})

    partial_facts = service.for_snapshot(partial, data_source="live")
    full_facts = service.for_snapshot(full, data_source="live")

    assert full_facts is not partial_facts
