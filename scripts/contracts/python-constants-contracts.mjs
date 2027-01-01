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
    `TRADING_RISK_MIN_PCT: Final[float] = ${shared.trading.risk_per_trade_min}`,
    `TRADING_RISK_MAX_PCT: Final[float] = ${shared.trading.risk_per_trade_max}`,
    `TRADING_RISK_DEFAULT_PCT: Final[int] = ${shared.trading.risk_per_trade_default}`,
    ...renderTuple("CONDITIONAL_PLAN_SETUP_VALUES", shared.trading.conditional_plan_setups),
    `ASSET_NOTE_MAX_LENGTH: Final[int] = ${shared.chart_assets.note_max_length}`,
    ...renderTuple("ALERTABLE_ASSET_KINDS", shared.chart_assets.alertable_kinds),
    "",
    `DEFAULT_QUEUE_TIMEOUT_SECONDS: Final[int] = ${shared.workflow_defaults.queue_timeout_seconds}`,
    `DEFAULT_PROVIDER_REQUEST_TIMEOUT_SECONDS: Final[int] = ${shared.workflow_defaults.provider_request_timeout_seconds}`,
    `DEFAULT_ANALYSIS_GLOBAL_TIMEOUT_SECONDS: Final[int] = ${shared.workflow_defaults.analysis_global_timeout_seconds}`,
    `DEFAULT_GATEWAY_SYNC_INTERVAL_SECONDS: Final[int] = ${shared.workflow_defaults.gateway_sync_interval_seconds}`,
    "",
    `MARKET_DATA_BARS_MIN: Final[int] = ${shared.market_data.bars_min}`,
    `MARKET_DATA_BARS_MAX: Final[int] = ${shared.market_data.bars_max}`,
    "",
    `CHAT_ATTACHMENT_MAX_BYTES: Final[int] = ${shared.chat_attachments.max_bytes}`,
    `CHAT_ATTACHMENT_MAX_PER_MESSAGE: Final[int] = ${shared.chat_attachments.max_per_message}`,
    `CHAT_ATTACHMENT_MAX_TOTAL_BYTES: Final[int] = ${shared.chat_attachments.max_total_bytes}`,
    `CHAT_ATTACHMENT_MAX_EDGE: Final[int] = ${shared.chat_attachments.max_edge}`,
    ...renderTuple("CHAT_ATTACHMENT_MIME_TYPES", shared.chat_attachments.mime_types),
    `CHAT_KLINE_MAX_ROWS: Final[int] = ${shared.chat_tools.kline_max_rows}`,
    "",
    `MAX_ANALYSIS_CUSTOM_INDICATORS: Final[int] = ${shared.indicators.max_custom_count}`,
    `WARMUP_CONVERGENCE_MULTIPLIER: Final[int] = ${shared.indicators.warmup_convergence_multiplier}`,
    "",
    `RESEARCH_BREADTH_BULL_MIN_PCT: Final[float] = ${Number(shared.research.breadth_bull_min_pct).toFixed(1)}`,
    `RESEARCH_BREADTH_BEAR_MAX_PCT: Final[float] = ${Number(shared.research.breadth_bear_max_pct).toFixed(1)}`,
    `RESEARCH_MIN_ANALOG_HISTORY_DAYS: Final[int] = ${shared.research.min_analog_history_days}`,
    `RESEARCH_MIN_ANALOG_SAMPLE_COUNT: Final[int] = ${shared.research.min_analog_sample_count}`,
    `RESEARCH_MACRO_SYNC_FRESH_HOURS: Final[int] = ${shared.research.macro_sync_fresh_hours}`,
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
  lines.push(...renderTuple("PRICE_ALERT_STATUS_VALUES", vocabularies.PriceAlertStatus), "");
  lines.push(...renderTuple("RECOGNITION_SCALE_VALUES", vocabularies.RecognitionScale), "");
  lines.push(...renderTuple("RECOGNITION_CATEGORY_VALUES", vocabularies.RecognitionCategory), "");
  lines.push(...renderTuple("POSITION_ACTION_VALUES", vocabularies.PositionActionKind), "");
  lines.push(...renderTuple("ANALOG_PRESET_VALUES", vocabularies.AnalogPresetId), "");
  while (lines.at(-1) === "") lines.pop();
  return `${lines.join("\n")}\n`;
}
