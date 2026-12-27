function renderStringLiteral(name, values, indent = "") {
  if (values.length === 1) {
    return [`${indent}${name} = Literal[${JSON.stringify(values[0])},]`];
  }
  return [
    `${indent}${name} = Literal[`,
    ...values.map((value) => `${indent}    ${JSON.stringify(value)},`),
    `${indent}]`,
  ];
}

function renderTuple(name, values, typeName = "str") {
  return [
    `${name}: Final[tuple[${typeName}, ...]] = (`,
    ...values.map((value) => `    ${JSON.stringify(value)},`),
    ")",
  ];
}

export function renderPythonConstantsModule(data) {
  const shared = data.shared;
  const timeframes = shared.timeframes.order;
  const priceScales = shared.price_scales;
  const vocabularies = shared.vocabularies;
  const lines = [
    "# 由 `pnpm run contracts:generate` 从 `shared_constants.json` 自动生成，请勿手改。",
    "from __future__ import annotations",
    "",
    "from enum import Enum",
    "from typing import Final, Literal",
    "",
    ...renderTuple("ANALYSIS_TIMEFRAMES", timeframes),
    ...renderStringLiteral("AnalysisTimeframe", timeframes),
    "",
    ...renderTuple("PRICE_SCALES", priceScales),
    `PriceScale = Literal[${priceScales.map((value) => JSON.stringify(value)).join(", ")}]`,
    "",
    "TIMEFRAME_MS: Final[dict[str, int]] = {",
    ...Object.entries(shared.timeframes.milliseconds).map(([key, value]) => `    ${JSON.stringify(key)}: ${value},`),
    "}",
    "",
    "TIMEFRAME_GRID_ORIGIN_MS: Final[dict[str, int]] = {",
    ...Object.entries(shared.timeframes.grid_origin_ms).map(([key, value]) => `    ${JSON.stringify(key)}: ${value},`),
    "}",
    "",
    `MIN_PLAN_RR: Final[float] = ${shared.trading.min_plan_rr}`,
    "",
    `WATCHLIST_MAX_SYMBOLS: Final[int] = ${shared.watchlist.max_symbols}`,
    `DEEPSEEK_BASE_URL: Final[str] = ${JSON.stringify(shared.provider.deepseek_base_url)}`,
    "",
    `DIGEST_UNCOVERED_SENTINEL: Final[str] = ${JSON.stringify(shared.sentinels.digest_uncovered)}`,
    `OBSERVATION_ZONE_PLAN_BASIS: Final[str] = ${JSON.stringify(shared.sentinels.observation_zone_plan_basis)}`,
    `INVALIDATION_LEVEL_PLAN_BASIS: Final[str] = ${JSON.stringify(shared.sentinels.invalidation_level_plan_basis)}`,
    "",
    ...renderTuple("MARKET_STREAM_CONNECTION_REASONS", shared.market_stream_connection_reasons),
    `STREAM_REASON_INVALID_SUBSCRIPTION: Final[str] = ${JSON.stringify(shared.market_stream_connection_reasons[0])}`,
    `STREAM_REASON_AUTH_FAILED: Final[str] = ${JSON.stringify(shared.market_stream_connection_reasons[1])}`,
    `STREAM_REASON_SERVER_BUSY: Final[str] = ${JSON.stringify(shared.market_stream_connection_reasons[2])}`,
    "",
    "TECHNICAL_INPUT_AUDIENCE: Final[dict[str, str]] = {",
    ...Object.entries(shared.technical_input_audience).map(
      ([key, value]) => `    ${JSON.stringify(key)}: ${JSON.stringify(value)},`,
    ),
    "}",
    "",
  ];

  for (const [name, values] of Object.entries(vocabularies)) {
    if (name === "TaskStatus") {
      lines.push("", "class TaskStatus(str, Enum):");
      for (const value of values) {
        lines.push(`    ${value} = ${JSON.stringify(value)}`);
      }
      lines.push("", "");
      continue;
    }
    if (name === "StatusCode") {
      lines.push("", "class StatusCode(str, Enum):");
      for (const value of values) {
        lines.push(`    ${value.toUpperCase()} = ${JSON.stringify(value)}`);
      }
      lines.push("", "");
      continue;
    }
    lines.push(...renderStringLiteral(name, values), "");
  }
  lines.push(...renderTuple("INDICATOR_PRESET_IDS", vocabularies.IndicatorPresetId, "IndicatorPresetId"), "");
  lines.push(...renderTuple("TRADE_DIRECTION_VALUES", vocabularies.TradeDirection), "");
  while (lines.at(-1) === "") lines.pop();
  return `${lines.join("\n")}\n`;
}
