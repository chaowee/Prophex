"""全市场三级内存选美漏斗（2 请求粗筛 → 内存 90D 日线精筛 → 零磁盘污染）。"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import UTC, datetime
from statistics import median
from threading import Event, Lock
from typing import Literal, Protocol

from prophex_gateway.models.research import MarketBreadthCandidate, MarketBreadthSummary
from prophex_gateway.services.infra.cache_utils import TTLLRUCache
from prophex_gateway.services.market.binance_client import BinanceClientError
from prophex_gateway.services.market.spot_perp_flow import compute_spot_perp_flow

_CACHE_TTL_SECONDS = 300.0
_MIN_LIQUID_QUOTE_VOLUME = 30_000_000.0
_MAX_FETCH_WORKERS = 6

BreadthProgressStage = Literal["catalog", "daily", "done"]
BreadthProgressCallback = Callable[[BreadthProgressStage, int, int, str | None], None]


class MarketBreadthCancelled(RuntimeError):
    """全市场广度扫描在检查点收到取消信号。"""


@dataclass
class _BreadthInFlight:
    event: Event = field(default_factory=Event)
    result: MarketBreadthSummary | None = None
    error: BaseException | None = None
    cancelled: bool = False


def _localize_regime_note(advancing_pct: float, language: str) -> str:
    en = language == "en-US"
    if advancing_pct >= 65.0:
        return (
            "Broad risk-on rotation across liquid alts" if en else "液态山寨普遍走强，风险偏好扩散"
        )
    if advancing_pct <= 35.0:
        return (
            "Defensive breadth contraction; watch BTC dominance"
            if en
            else "全市场广度收缩偏防御，注意资金向主流集中"
        )
    return "Mixed selective rotation" if en else "结构分化轮动，精选相对强弱龙头"


def _localize_summary(summary: MarketBreadthSummary, language: str) -> MarketBreadthSummary:
    if summary.status != "ok" or summary.advancing_pct is None:
        return summary
    return summary.model_copy(
        update={"regime_note": _localize_regime_note(summary.advancing_pct, language)}
    )


class BreadthMarketClient(Protocol):
    def get_ticker_24h(self) -> dict[str, dict[str, object]]: ...

    def get_all_premium_index(self) -> dict[str, dict[str, str]]: ...

    def get_klines(
        self, symbol: str, interval: str = "1d", limit: int = 90
    ) -> list[dict[str, object]]: ...

    def get_spot_klines(
        self, symbol: str, interval: str = "1h", limit: int = 14
    ) -> list[dict[str, object]]: ...


def _as_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        num = float(str(value))
    except ValueError:
        return None
    return num if math.isfinite(num) else None


def _classify_binance_error(
    exc: BinanceClientError,
) -> Literal["upstream_unavailable", "region_restricted", "rate_limited"]:
    code = (exc.code or "").lower()
    detail = (exc.detail or "").lower()
    if "451" in code or "451" in detail or "restricted" in detail or "403" in code:
        return "region_restricted"
    if "429" in code or "418" in code or "rate" in code:
        return "rate_limited"
    return "upstream_unavailable"


def _daily_metrics(
    rows: Sequence[Mapping[str, object]],
    btc_ret_7d: float | None,
    btc_ret_30d: float | None,
    btc_broke_low: bool,
) -> tuple[float | None, float | None, float | None, bool | None, bool | None, str | None]:
    closes = [v for row in rows if (v := _as_float(row.get("close"))) is not None and v > 0]
    lows = [v for row in rows if (v := _as_float(row.get("low"))) is not None and v > 0]
    vols = [v for row in rows if (v := _as_float(row.get("volume"))) is not None and v >= 0]
    if len(closes) < 22:
        return None, None, None, None, None, None

    cur = closes[-1]
    ret7 = (cur - closes[-8]) / closes[-8] * 100.0 if len(closes) >= 8 else None
    ret30 = (cur - closes[-31]) / closes[-31] * 100.0 if len(closes) >= 31 else None
    rs7 = round(ret7 - btc_ret_7d, 2) if ret7 is not None and btc_ret_7d is not None else None
    rs30 = round(ret30 - btc_ret_30d, 2) if ret30 is not None and btc_ret_30d is not None else None

    ma20 = sum(closes[-20:]) / 20.0
    above_ma20 = cur > ma20
    above_ma50 = cur > (sum(closes[-50:]) / 50.0) if len(closes) >= 50 else None

    rvol20: float | None = None
    if len(vols) >= 21:
        avg_v = sum(vols[-21:-1]) / 20.0
        if avg_v > 0:
            rvol20 = round(vols[-1] / avg_v, 2)

    div_note: str | None = None
    if btc_broke_low and len(lows) >= 45:
        prior_low = min(lows[-45:-10])
        recent_low = min(lows[-10:])
        if prior_low > 0 and recent_low > prior_low * 1.01:
            div_note = "resilient_higher_low_vs_btc"

    return rs7, rs30, rvol20, above_ma20, above_ma50, div_note


class MarketBreadthScanner:
    """无磁盘落盘的全市场广度与相对强弱漏斗（带 5 分钟内存缓存）。"""

    def __init__(
        self,
        client: BreadthMarketClient | None,
        *,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self._client = client
        self._now_fn = now_fn or (lambda: datetime.now(UTC))
        self._cache = TTLLRUCache[MarketBreadthSummary](max_size=4, ttl_seconds=_CACHE_TTL_SECONDS)
        self._inflight_lock = Lock()
        self._inflight: dict[str, _BreadthInFlight] = {}
        self._last_cache_key: str = "top:50"

    def cached_latest(
        self, *, language: str = "zh-CN", top_n: int | None = None
    ) -> MarketBreadthSummary | None:
        key = f"top:{top_n}" if top_n is not None else self._last_cache_key
        cached = self._cache.get(key)
        if cached is None:
            return None
        return _localize_summary(cached, language)

    def scan(
        self,
        *,
        watchlist_symbols: Sequence[str] = (),
        top_n: int = 50,
        force: bool = False,
        language: str = "zh-CN",
        should_stop: Callable[[], bool] | None = None,
        progress: BreadthProgressCallback | None = None,
    ) -> MarketBreadthSummary:
        cache_key = f"top:{top_n}"
        if not force:
            cached = self._cache.get(cache_key)
            if cached is not None:
                return _localize_summary(cached, language)
        flight: _BreadthInFlight | None = None
        while True:
            if should_stop is not None and should_stop():
                raise MarketBreadthCancelled("breadth_scan_cancelled")
            with self._inflight_lock:
                existing = self._inflight.get(cache_key)
                if existing is None:
                    flight = _BreadthInFlight()
                    self._inflight[cache_key] = flight
                    owns = True
                elif force or progress is not None:
                    # 强制刷新或携带实时进度回调的调用方不复用旧的在飞扫描。
                    flight = None
                    owns = True
                else:
                    flight = existing
                    owns = False
            if owns:
                break
            assert flight is not None
            while not flight.event.wait(timeout=0.1):
                if should_stop is not None and should_stop():
                    raise MarketBreadthCancelled("breadth_scan_cancelled")
            if flight.error is not None:
                raise flight.error
            if flight.cancelled or flight.result is None:
                continue
            return _localize_summary(flight.result, language)

        try:
            summary = self._scan_live(
                watchlist_symbols=watchlist_symbols,
                top_n=top_n,
                language=language,
                should_stop=should_stop,
                progress=progress,
            )
            if flight is not None:
                flight.result = summary
            if summary.status == "ok":
                self._cache.set(cache_key, summary)
                self._last_cache_key = cache_key
            return summary
        except MarketBreadthCancelled:
            if flight is not None:
                flight.cancelled = True
            raise
        except BaseException as exc:
            if flight is not None:
                flight.error = exc
            raise
        finally:
            if flight is not None:
                with self._inflight_lock:
                    if self._inflight.get(cache_key) is flight:
                        self._inflight.pop(cache_key, None)
                    flight.event.set()

    def _scan_live(
        self,
        *,
        watchlist_symbols: Sequence[str],
        top_n: int,
        language: str,
        should_stop: Callable[[], bool] | None,
        progress: BreadthProgressCallback | None,
    ) -> MarketBreadthSummary:
        client = self._client
        if client is None:
            return MarketBreadthSummary(
                status="upstream_unavailable",
                error_detail="Market client unavailable.",
            )

        if should_stop is not None and should_stop():
            raise MarketBreadthCancelled("breadth_scan_cancelled")
        if progress is not None:
            progress("catalog", 0, 1, None)

        now = self._now_fn().astimezone(UTC)
        now_ms = int(now.timestamp() * 1000)
        pool = ThreadPoolExecutor(max_workers=_MAX_FETCH_WORKERS)
        aborted = False
        try:
            try:
                tickers_fut = pool.submit(client.get_ticker_24h)
                premiums_fut = pool.submit(client.get_all_premium_index)
                tickers = tickers_fut.result()
                premiums = premiums_fut.result()
            except BinanceClientError as exc:
                return MarketBreadthSummary(
                    status=_classify_binance_error(exc),
                    captured_at=now,
                    error_detail=exc.detail or exc.code,
                )

            if should_stop is not None and should_stop():
                aborted = True
                raise MarketBreadthCancelled("breadth_scan_cancelled")

            usdt_rows: list[tuple[str, float, float, float, float | None]] = []
            for sym, row in tickers.items():
                if not sym.endswith("USDT"):
                    continue
                price = _as_float(row.get("price"))
                chg = _as_float(row.get("change_pct"))
                qvol = _as_float(row.get("quote_volume"))
                if price is None or chg is None or qvol is None or price <= 0 or qvol <= 0:
                    continue
                prem = premiums.get(sym)
                funding = _as_float(prem.get("lastFundingRate")) if prem else None
                usdt_rows.append((sym, price, chg, qvol, funding))

            usdt_rows.sort(key=lambda item: item[3], reverse=True)
            liquid = [r for r in usdt_rows if r[3] >= _MIN_LIQUID_QUOTE_VOLUME][: max(10, top_n)]
            if not liquid:
                liquid = usdt_rows[: max(10, top_n)]
            if not liquid:
                return MarketBreadthSummary(
                    status="upstream_unavailable",
                    captured_at=now,
                    error_detail="No liquid USDT perpetual symbols returned.",
                )

            advancing = sum(1 for item in liquid if item[2] > 0)
            advancing_pct = round(advancing / len(liquid) * 100.0, 1)
            med_chg = round(median([item[2] for item in liquid]), 2)
            fundings = [item[4] for item in liquid if item[4] is not None]
            med_funding = round(median(fundings), 6) if fundings else None
            total_qvol = sum(item[3] for item in liquid)
            btc_row = next((item for item in usdt_rows if item[0] == "BTCUSDT"), None)
            btc_share = (
                round(btc_row[3] / total_qvol * 100.0, 1) if btc_row and total_qvol > 0 else None
            )
            btc_chg = btc_row[2] if btc_row else 0.0

            # 二级入围：Top 6 相对 BTC 强势 + Top 4 极端负费率轧空苗头 + 自选核心参照（上限 14 币）
            watch_set = {s.upper() for s in watchlist_symbols}
            by_sym = {item[0]: item for item in usdt_rows}
            shortlist: list[str] = []
            for item in sorted(liquid, key=lambda r: r[2] - btc_chg, reverse=True)[:6]:
                if item[0] not in shortlist:
                    shortlist.append(item[0])
            for item in sorted(
                [r for r in liquid if r[4] is not None and r[4] < -0.0001],
                key=lambda r: r[4] if r[4] is not None else 0.0,
            )[:4]:
                if item[0] not in shortlist:
                    shortlist.append(item[0])
            for sym in watchlist_symbols:
                up = sym.upper()
                if up in by_sym and up not in shortlist and len(shortlist) < 14:
                    shortlist.append(up)
            if "BTCUSDT" in by_sym and "BTCUSDT" not in shortlist:
                shortlist.insert(0, "BTCUSDT")

            # 并发拉取基准 BTC 与二级入围标的 90D 日线（分批受控并发，批间支持即时取消与进度上报）
            fetch_daily_syms = list(dict.fromkeys(["BTCUSDT", *shortlist]))
            daily_by_sym: dict[str, list[dict[str, object]]] = {}
            daily_errors: dict[str, BinanceClientError] = {}
            total_daily = len(fetch_daily_syms)
            done_daily = 0
            if progress is not None:
                progress("daily", 0, total_daily, None)

            def _fetch_daily(
                symbol: str,
            ) -> tuple[str, list[dict[str, object]] | None, BinanceClientError | None]:
                if should_stop is not None and should_stop():
                    return symbol, None, None
                try:
                    return symbol, client.get_klines(symbol, interval="1d", limit=90), None
                except BinanceClientError as exc:
                    return symbol, None, exc

            for offset in range(0, total_daily, _MAX_FETCH_WORKERS):
                if should_stop is not None and should_stop():
                    aborted = True
                    raise MarketBreadthCancelled("breadth_scan_cancelled")
                batch = fetch_daily_syms[offset : offset + _MAX_FETCH_WORKERS]
                futures = [pool.submit(_fetch_daily, sym) for sym in batch]
                for fut in as_completed(futures):
                    if should_stop is not None and should_stop():
                        aborted = True
                        raise MarketBreadthCancelled("breadth_scan_cancelled")
                    sym_key, rows, err = fut.result()
                    if rows is not None:
                        daily_by_sym[sym_key] = rows
                    elif err is not None:
                        daily_errors[sym_key] = err
                    done_daily += 1
                    if progress is not None:
                        progress("daily", done_daily, total_daily, sym_key)

            if should_stop is not None and should_stop():
                aborted = True
                raise MarketBreadthCancelled("breadth_scan_cancelled")

            if fetch_daily_syms and not daily_by_sym:
                err_priority = {"region_restricted": 3, "rate_limited": 2}
                primary_daily_err: BinanceClientError | None = None
                primary_rank = 0
                for sym in fetch_daily_syms:
                    err = daily_errors.get(sym)
                    if err is None:
                        continue
                    rank = err_priority.get(_classify_binance_error(err), 1)
                    if primary_daily_err is None or rank > primary_rank:
                        primary_daily_err = err
                        primary_rank = rank
                return MarketBreadthSummary(
                    status=(
                        _classify_binance_error(primary_daily_err)
                        if primary_daily_err is not None
                        else "upstream_unavailable"
                    ),
                    captured_at=now,
                    error_detail=(
                        primary_daily_err.detail or primary_daily_err.code
                        if primary_daily_err is not None
                        else "All daily kline requests failed."
                    ),
                )

            btc_ret7: float | None = None
            btc_ret30: float | None = None
            btc_broke_low = False
            btc_klines = daily_by_sym.get("BTCUSDT", [])
            if btc_klines:
                btc_closes = [
                    v for r in btc_klines if (v := _as_float(r.get("close"))) is not None and v > 0
                ]
                btc_lows = [
                    v for r in btc_klines if (v := _as_float(r.get("low"))) is not None and v > 0
                ]
                if len(btc_closes) >= 31:
                    btc_ret7 = (btc_closes[-1] - btc_closes[-8]) / btc_closes[-8] * 100.0
                    btc_ret30 = (btc_closes[-1] - btc_closes[-31]) / btc_closes[-31] * 100.0
                if len(btc_lows) >= 45:
                    btc_broke_low = min(btc_lows[-10:]) < min(btc_lows[-45:-10])

            candidates: list[MarketBreadthCandidate] = []
            ma20_flags: list[bool] = []
            for sym in shortlist:
                sym_row = by_sym.get(sym)
                if sym_row is None:
                    continue
                _s, sym_price, sym_chg, sym_qvol, sym_funding = sym_row
                rs7, rs30, rvol20, above20, above50, div_note = _daily_metrics(
                    daily_by_sym.get(sym, ()), btc_ret7, btc_ret30, btc_broke_low
                )
                if above20 is not None:
                    ma20_flags.append(above20)

                tag: Literal[
                    "leader", "resilient_divergence", "funding_squeeze", "watchlist_peer", "weak"
                ] = "watchlist_peer"
                if div_note is not None:
                    tag = "resilient_divergence"
                elif sym_funding is not None and sym_funding <= -0.0002:
                    tag = "funding_squeeze"
                elif (rs7 is not None and rs7 >= 5.0) or (rs30 is not None and rs30 >= 12.0):
                    tag = "leader"
                elif rs7 is not None and rs7 <= -6.0:
                    tag = "weak"

                candidates.append(
                    MarketBreadthCandidate(
                        symbol=sym,
                        in_watchlist=sym in watch_set,
                        last_price=sym_price,
                        change_24h_pct=round(sym_chg, 2),
                        quote_volume_24h=round(sym_qvol, 2),
                        funding_rate=sym_funding,
                        rs_7d_vs_btc_pct=rs7,
                        rs_30d_vs_btc_pct=rs30,
                        rvol_20d=rvol20,
                        above_ma20=above20,
                        above_ma50=above50,
                        divergence_note=div_note,
                        tag=tag,
                    )
                )

            candidates.sort(
                key=lambda item: (
                    0 if item.tag in {"resilient_divergence", "leader", "funding_squeeze"} else 1,
                    -(item.rs_7d_vs_btc_pct or -999.0),
                )
            )

            # 对最终 Top 6 并发补拉同窗已收盘现货流对照，区分现货真买盘 vs 永续杠杆推升
            top_count = min(6, len(candidates))

            def _fetch_flow_state(cand: MarketBreadthCandidate) -> str | None:
                if should_stop is not None and should_stop():
                    return None
                try:
                    perp_1h = client.get_klines(cand.symbol, interval="1h", limit=14)
                    if should_stop is not None and should_stop():
                        return None
                    spot_1h = client.get_spot_klines(cand.symbol, interval="1h", limit=14)
                    flow = compute_spot_perp_flow(spot_1h, perp_1h, timeframe="1h", now_ms=now_ms)
                    return flow.flow_divergence_state if flow.spot_available else None
                except BinanceClientError:
                    return None

            if top_count > 0:
                if should_stop is not None and should_stop():
                    aborted = True
                    raise MarketBreadthCancelled("breadth_scan_cancelled")
                flow_futs = [
                    pool.submit(_fetch_flow_state, cand) for cand in candidates[:top_count]
                ]
                for idx, flow_fut in enumerate(flow_futs):
                    if should_stop is not None and should_stop():
                        aborted = True
                        raise MarketBreadthCancelled("breadth_scan_cancelled")
                    flow_state = flow_fut.result()
                    if flow_state is not None:
                        candidates[idx] = candidates[idx].model_copy(
                            update={"spot_perp_state": flow_state}
                        )
        except BaseException:
            aborted = True
            raise
        finally:
            pool.shutdown(wait=not aborted, cancel_futures=aborted)

        if should_stop is not None and should_stop():
            raise MarketBreadthCancelled("breadth_scan_cancelled")

        above_ma20_pct = (
            round(sum(1 for f in ma20_flags if f) / len(ma20_flags) * 100.0, 1)
            if ma20_flags
            else None
        )
        regime_note = _localize_regime_note(advancing_pct, language)

        summary = MarketBreadthSummary(
            status="ok",
            captured_at=now,
            universe_size=len(liquid),
            advancing_pct=advancing_pct,
            median_change_24h_pct=med_chg,
            median_funding_rate=med_funding,
            btc_volume_share_pct=btc_share,
            above_ma20_pct=above_ma20_pct,
            regime_note=regime_note,
            candidates=candidates,
        )
        if progress is not None:
            progress("done", total_daily, total_daily, None)
        return summary
