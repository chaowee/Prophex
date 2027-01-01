"""免 Key 免费公开宏观（FRED CSV / Yahoo Finance Chart v8 / Stooq CSV）与 Deribit 公开期权 REST 客户端。

全部经由共享 `ProxyRuntime` 与代际 `HttpClientPool` 发起请求；每个客户端独立向调用方
报告 `region_restricted`（403/451）、`rate_limited`（418/429）或网络错误，绝不互相污染退避。
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Final
from urllib.parse import quote

import httpx

from prophex_gateway.contracts.generated import (
    ResearchSourceHealth,
)
from prophex_gateway.models.research import (
    DeribitOptionWallSnapshot,
    OptionExpirySummary,
    OptionStrikeWall,
)
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.http_client_pool import HttpClientPool
from prophex_gateway.services.infra.http_security import HttpSecurityError, read_bounded_bytes
from prophex_gateway.services.infra.proxy import ProxyRuntime
from prophex_gateway.services.infra.upstream_errors import (
    classify_httpx_transport_error,
    classify_upstream_http_health,
)

_MAX_MACRO_BODY_BYTES: Final[int] = 16 * 1024 * 1024
_MAX_ERROR_PREVIEW_BYTES: Final[int] = 4096

FRED_CSV_URL: Final[str] = "https://fred.stlouisfed.org/graph/fredgraph.csv"
YAHOO_CHART_BASE_URL: Final[str] = "https://query1.finance.yahoo.com/v8/finance/chart"
YAHOO_CHART_FALLBACK_URL: Final[str] = "https://query2.finance.yahoo.com/v8/finance/chart"
STOOQ_CSV_URL: Final[str] = "https://stooq.com/q/d/l/"
DERIBIT_BOOK_SUMMARY_URL: Final[str] = (
    "https://www.deribit.com/api/v2/public/get_book_summary_by_currency"
)
_STOOQ_LIMIT_MARKERS: Final[tuple[str, ...]] = (
    "exceeded",
    "daily hits limit",
    "apikey",
)
_ISO_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_BROWSER_USER_AGENT: Final[str] = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_DERIBIT_INSTRUMENT_RE = re.compile(
    r"^(?P<ccy>[A-Z]+)-(?P<expiry>\d{1,2}[A-Z]{3}\d{2})-(?P<strike>\d+(?:\.\d+)?)-(?P<kind>[CP])$"
)
_MONTH_MAP: Final[dict[str, int]] = {
    "JAN": 1,
    "FEB": 2,
    "MAR": 3,
    "APR": 4,
    "MAY": 5,
    "JUN": 6,
    "JUL": 7,
    "AUG": 8,
    "SEP": 9,
    "OCT": 10,
    "NOV": 11,
    "DEC": 12,
}


class MacroUpstreamError(RuntimeError):
    """公开数据源失败异常：明确区分地区受限、限流与普通网络故障。"""

    def __init__(self, health: ResearchSourceHealth, code: str, detail: str) -> None:
        super().__init__(detail)
        self.health = health
        self.code = code
        self.detail = detail


def _classify_http_status(status_code: int, body_preview: str) -> MacroUpstreamError:
    health = classify_upstream_http_health(status_code)
    if health == "region_restricted":
        return MacroUpstreamError(
            "region_restricted",
            f"http_{status_code}",
            f"Upstream rejected current egress (HTTP {status_code}; region/access restricted).",
        )
    if health == "rate_limited":
        return MacroUpstreamError(
            "rate_limited",
            f"http_{status_code}",
            f"Upstream rate limited request (HTTP {status_code}).",
        )
    snippet = body_preview.strip()[:120]
    return MacroUpstreamError(
        "error",
        f"http_{status_code}",
        f"Upstream returned HTTP {status_code}: {snippet}" if snippet else f"HTTP {status_code}",
    )


def _fetch_bounded_text(
    pool: HttpClientPool,
    *,
    url: str,
    params: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
    proxy_runtime: ProxyRuntime | None = None,
    force_pool: bool = True,
    timeout: httpx.Timeout | None = None,
) -> tuple[int, str]:
    """流式读取公开宏观/期权响应正文，边读边校验字节上限，防止超长响应打爆内存。"""
    try:
        if proxy_runtime is not None and not force_pool:
            with pool.lease_for_url(proxy_runtime, url, force_pool=False, timeout=timeout) as (
                client,
                _is_direct,
            ):
                return _stream_text(client, url, params=params, headers=headers)
        with pool.lease() as client:
            return _stream_text(client, url, params=params, headers=headers)
    except HttpSecurityError as exc:
        raise MacroUpstreamError("error", exc.code, exc.detail or exc.code) from exc
    except httpx.HTTPError as exc:
        code, detail = classify_httpx_transport_error(exc)
        raise MacroUpstreamError("error", code, detail) from exc


def _stream_text(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, str] | None,
    headers: dict[str, str] | None,
) -> tuple[int, str]:
    with client.stream("GET", url, params=params, headers=headers) as response:
        if response.status_code != 200:
            preview = read_bounded_bytes(
                response, max_bytes=_MAX_ERROR_PREVIEW_BYTES, fail_on_overflow=False
            ).decode("utf-8", errors="replace")
            return response.status_code, preview
        body = read_bounded_bytes(
            response, max_bytes=_MAX_MACRO_BODY_BYTES, fail_on_overflow=True
        ).decode("utf-8", errors="replace")
        return 200, body


def _default_pool(
    proxy_runtime: ProxyRuntime | None,
    timeout_seconds: float,
    target_url: str,
) -> HttpClientPool:
    timeout = httpx.Timeout(timeout_seconds, connect=min(10.0, timeout_seconds))
    if proxy_runtime is None:
        return HttpClientPool(lambda: httpx.Client(timeout=timeout, trust_env=False))
    return HttpClientPool(
        lambda: proxy_runtime.build_client(timeout=timeout, target_url=target_url),
        generation=lambda: proxy_runtime.generation,
    )


def _parse_deribit_expiry(raw: str) -> str:
    match = re.fullmatch(r"(\d{1,2})([A-Z]{3})(\d{2})", raw)
    if match is None:
        return raw
    day = int(match.group(1))
    month = _MONTH_MAP.get(match.group(2))
    year = 2000 + int(match.group(3))
    if month is None:
        return raw
    return f"{year:04d}-{month:02d}-{day:02d}"


def parse_fred_csv(text: str) -> list[tuple[str, float]]:
    """解析 FRED fredgraph.csv，跳过 `.` 节假日空值与非有限数。"""
    reader = csv.reader(io.StringIO(text.strip()))
    header = next(reader, None)
    if not header or len(header) < 2:
        raise MacroUpstreamError("error", "invalid_csv", "FRED CSV header missing.")
    points: list[tuple[str, float]] = []
    for row in reader:
        if len(row) < 2:
            continue
        day = row[0].strip()
        raw_val = row[1].strip()
        if not day or not raw_val or raw_val == ".":
            continue
        try:
            val = float(raw_val)
        except ValueError:
            continue
        if math.isfinite(val):
            points.append((day, val))
    return points


def parse_yahoo_chart_json(payload: object) -> list[tuple[str, float]]:
    """解析 Yahoo Finance v8 chart JSON 日线收盘序列，按交易日去重并升序排列。"""
    if not isinstance(payload, dict):
        raise MacroUpstreamError("error", "invalid_json", "Yahoo chart payload must be an object.")
    chart = payload.get("chart")
    if not isinstance(chart, dict):
        raise MacroUpstreamError("error", "invalid_payload", "Yahoo chart object missing.")
    results = chart.get("result")
    if not isinstance(results, list) or not results or not isinstance(results[0], dict):
        err = chart.get("error")
        detail = str(err.get("description") if isinstance(err, dict) else err or "empty result")
        raise MacroUpstreamError(
            "error", "invalid_payload", f"Yahoo chart missing result: {detail}"
        )
    first = results[0]
    timestamps = first.get("timestamp")
    indicators = first.get("indicators")
    quotes = indicators.get("quote") if isinstance(indicators, dict) else None
    closes = (
        quotes[0].get("close")
        if isinstance(quotes, list) and quotes and isinstance(quotes[0], dict)
        else None
    )
    if not isinstance(timestamps, list) or not isinstance(closes, list):
        raise MacroUpstreamError("error", "invalid_payload", "Yahoo chart missing timestamp/close.")

    by_day: dict[str, float] = {}
    for raw_ts, raw_close in zip(timestamps, closes, strict=False):
        if not isinstance(raw_ts, (int, float)) or not isinstance(raw_close, (int, float)):
            continue
        val = float(raw_close)
        if not math.isfinite(val) or val <= 0:
            continue
        day = datetime.fromtimestamp(float(raw_ts), tz=UTC).strftime("%Y-%m-%d")
        by_day[day] = round(val, 4)
    return sorted(by_day.items())


def parse_stooq_csv(text: str) -> list[tuple[str, float]]:
    """解析 Stooq 日线 CSV（Date,Open,High,Low,Close...），显式识别限额与空响应。"""
    stripped = text.strip()
    lowered = stripped[:240].lower()
    if not stripped or lowered == "no data":
        raise MacroUpstreamError("error", "empty_csv", "Stooq returned empty CSV.")
    if any(marker in lowered for marker in _STOOQ_LIMIT_MARKERS):
        raise MacroUpstreamError(
            "rate_limited",
            "stooq_daily_limit",
            "Stooq daily hits limit reached for current egress.",
        )
    reader = csv.reader(io.StringIO(stripped))
    header = next(reader, None)
    if not header:
        raise MacroUpstreamError("error", "invalid_csv", "Stooq CSV header missing.")
    cols = [col.strip().lower() for col in header]
    if "date" not in cols or "close" not in cols:
        raise MacroUpstreamError("error", "invalid_csv", "Stooq CSV missing Date/Close columns.")
    date_idx = cols.index("date")
    close_idx = cols.index("close")
    by_day: dict[str, float] = {}
    for row in reader:
        if len(row) <= max(date_idx, close_idx):
            continue
        day = row[date_idx].strip()
        raw_close = row[close_idx].strip()
        if not _ISO_DAY_RE.fullmatch(day) or not raw_close:
            continue
        try:
            val = float(raw_close)
        except ValueError:
            continue
        if math.isfinite(val) and val > 0:
            by_day[day] = round(val, 4)
    return sorted(by_day.items())


class FredCsvClient:
    def __init__(
        self,
        *,
        proxy_runtime: ProxyRuntime | None = None,
        pool: HttpClientPool | None = None,
        base_url: str = FRED_CSV_URL,
        timeout_seconds: float = 20.0,
    ) -> None:
        self._base_url = base_url
        self._pool = pool or _default_pool(proxy_runtime, timeout_seconds, base_url)

    def close(self) -> None:
        self._pool.close()

    def fetch_series(
        self, series_id: str, *, start_date: str | None = None
    ) -> list[tuple[str, float]]:
        params: dict[str, str] = {"id": series_id}
        if start_date:
            params["cosd"] = start_date
        status_code, text = _fetch_bounded_text(self._pool, url=self._base_url, params=params)
        if status_code != 200:
            raise _classify_http_status(status_code, text)
        return parse_fred_csv(text)


class YahooChartClient:
    def __init__(
        self,
        *,
        proxy_runtime: ProxyRuntime | None = None,
        pool: HttpClientPool | None = None,
        base_url: str = YAHOO_CHART_BASE_URL,
        fallback_base_url: str | None = YAHOO_CHART_FALLBACK_URL,
        timeout_seconds: float = 20.0,
    ) -> None:
        primary = base_url.rstrip("/")
        use_fallback = (
            fallback_base_url.rstrip("/")
            if fallback_base_url and primary == YAHOO_CHART_BASE_URL
            else None
        )
        self._base_urls: tuple[str, ...] = (
            (primary, use_fallback) if use_fallback and use_fallback != primary else (primary,)
        )
        self._proxy_runtime = proxy_runtime
        self._force_pool = pool is not None
        self._timeout = httpx.Timeout(timeout_seconds, connect=min(10.0, timeout_seconds))
        self._pool = pool or _default_pool(proxy_runtime, timeout_seconds, primary)

    def close(self) -> None:
        self._pool.close()

    def fetch_daily_close(
        self, ticker: str, *, range_window: str = "2y"
    ) -> list[tuple[str, float]]:
        encoded = quote(ticker, safe="")
        last_err: MacroUpstreamError | None = None
        body_text: str | None = None
        for idx, base in enumerate(self._base_urls):
            url = f"{base}/{encoded}"
            try:
                status_code, text = _fetch_bounded_text(
                    self._pool,
                    url=url,
                    params={"range": range_window, "interval": "1d"},
                    headers={"User-Agent": _BROWSER_USER_AGENT},
                    proxy_runtime=self._proxy_runtime,
                    force_pool=self._force_pool,
                    timeout=self._timeout,
                )
            except MacroUpstreamError as exc:
                last_err = exc
                continue
            if status_code == 200:
                body_text = text
                break
            last_err = _classify_http_status(status_code, text)
            retryable = status_code in {403, 418, 429, 451} or status_code >= 500
            if not retryable or idx == len(self._base_urls) - 1:
                raise last_err
        if body_text is None:
            raise last_err or MacroUpstreamError("error", "network_error", "Yahoo request failed.")
        try:
            payload = json.loads(body_text)
        except ValueError as exc:
            raise MacroUpstreamError(
                "error", "invalid_json", "Yahoo Finance returned non-JSON body."
            ) from exc
        return parse_yahoo_chart_json(payload)


class StooqCsvClient:
    """Stooq 公开日线 CSV 尽力冷备客户端（在 Yahoo 限流或故障时兜底跨资产日线）。"""

    def __init__(
        self,
        *,
        proxy_runtime: ProxyRuntime | None = None,
        pool: HttpClientPool | None = None,
        base_url: str = STOOQ_CSV_URL,
        timeout_seconds: float = 15.0,
    ) -> None:
        self._base_url = base_url
        self._pool = pool or _default_pool(proxy_runtime, timeout_seconds, base_url)

    def close(self) -> None:
        self._pool.close()

    def fetch_daily_close(self, symbol: str) -> list[tuple[str, float]]:
        status_code, text = _fetch_bounded_text(
            self._pool,
            url=self._base_url,
            params={"s": symbol, "i": "d"},
            headers={"User-Agent": _BROWSER_USER_AGENT},
        )
        if status_code != 200:
            raise _classify_http_status(status_code, text)
        return parse_stooq_csv(text)


class DeribitPublicClient:
    def __init__(
        self,
        *,
        proxy_runtime: ProxyRuntime | None = None,
        pool: HttpClientPool | None = None,
        base_url: str = DERIBIT_BOOK_SUMMARY_URL,
        timeout_seconds: float = 15.0,
        now_fn: Callable[[], datetime] | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._base_url = base_url
        self._pool = pool or _default_pool(proxy_runtime, timeout_seconds, base_url)
        self._now_fn = now_fn or clock.now

    def close(self) -> None:
        self._pool.close()

    def fetch_option_wall(self, currency: str = "BTC") -> DeribitOptionWallSnapshot:
        ccy = currency.upper()
        status_code, text = _fetch_bounded_text(
            self._pool, url=self._base_url, params={"currency": ccy, "kind": "option"}
        )
        if status_code != 200:
            raise _classify_http_status(status_code, text)
        try:
            payload = json.loads(text)
        except ValueError as exc:
            raise MacroUpstreamError(
                "error", "invalid_json", "Deribit returned non-JSON body."
            ) from exc
        rows = payload.get("result") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise MacroUpstreamError(
                "error", "invalid_payload", "Deribit payload missing result list."
            )

        by_strike: dict[float, list[float]] = {}
        by_expiry: dict[str, list[float]] = {}
        total_call = 0.0
        total_put = 0.0
        weighted_iv_sum = 0.0
        weighted_iv_oi = 0.0
        underlying: float | None = None

        for row in rows:
            if not isinstance(row, dict):
                continue
            instrument = str(row.get("instrument_name") or "")
            match = _DERIBIT_INSTRUMENT_RE.fullmatch(instrument)
            if match is None:
                continue
            oi_raw = row.get("open_interest")
            if not isinstance(oi_raw, (int, float)) or not math.isfinite(oi_raw) or oi_raw <= 0:
                continue
            oi = float(oi_raw)
            strike = float(match.group("strike"))
            kind = match.group("kind")
            expiry = _parse_deribit_expiry(match.group("expiry"))

            if underlying is None:
                raw_u = row.get("underlying_price")
                if isinstance(raw_u, (int, float)) and math.isfinite(raw_u) and raw_u > 0:
                    underlying = float(raw_u)

            iv_raw = row.get("mark_iv")
            if isinstance(iv_raw, (int, float)) and math.isfinite(iv_raw) and iv_raw > 0:
                weighted_iv_sum += float(iv_raw) * oi
                weighted_iv_oi += oi

            s_acc = by_strike.setdefault(strike, [0.0, 0.0])
            e_acc = by_expiry.setdefault(expiry, [0.0, 0.0])
            if kind == "C":
                s_acc[0] += oi
                e_acc[0] += oi
                total_call += oi
            else:
                s_acc[1] += oi
                e_acc[1] += oi
                total_put += oi

        strikes = [
            OptionStrikeWall(
                strike=strike,
                call_oi=round(vals[0], 2),
                put_oi=round(vals[1], 2),
                total_oi=round(vals[0] + vals[1], 2),
            )
            for strike, vals in sorted(by_strike.items())
        ]
        # 只保留围绕现价或全市场最集中的 18 档行权价供前端渲染，防止长尾噪声。
        if underlying is not None and strikes:
            near_strikes = [
                s for s in strikes if 0.55 * underlying <= s.strike <= 1.55 * underlying
            ]
            distribution_source = near_strikes if len(near_strikes) >= 6 else strikes
        else:
            distribution_source = strikes
        distribution = sorted(
            sorted(distribution_source, key=lambda item: item.total_oi, reverse=True)[:18],
            key=lambda item: item.strike,
        )
        top_puts = sorted(strikes, key=lambda item: item.put_oi, reverse=True)[:5]
        top_calls = sorted(strikes, key=lambda item: item.call_oi, reverse=True)[:5]
        expiries = [
            OptionExpirySummary(
                expiry_date=exp,
                call_oi=round(vals[0], 2),
                put_oi=round(vals[1], 2),
                total_oi=round(vals[0] + vals[1], 2),
            )
            for exp, vals in sorted(
                by_expiry.items(), key=lambda kv: kv[1][0] + kv[1][1], reverse=True
            )[:6]
        ]
        return DeribitOptionWallSnapshot(
            currency=ccy,
            status="ok",
            captured_at=self._now_fn().astimezone(UTC),
            underlying_price=round(underlying, 2) if underlying is not None else None,
            total_call_oi=round(total_call, 2),
            total_put_oi=round(total_put, 2),
            put_call_ratio=round(total_put / total_call, 3) if total_call > 0 else None,
            avg_mark_iv=round(weighted_iv_sum / weighted_iv_oi, 2) if weighted_iv_oi > 0 else None,
            top_put_strikes=top_puts,
            top_call_strikes=top_calls,
            strike_distribution=distribution,
            major_expiries=expiries,
        )
