import { describe, expect, it } from "vitest";

import { SENTIMENT_STATE_KINDS, formatSentimentStateKind, formatSentimentStateValue } from "./report-state-labels";

describe("四状态标签", () => {
  it("maps every enum value to its zh label", () => {
    expect(formatSentimentStateValue("crowding_state", "crowded_longs", "zh-CN")).toBe("多头拥挤");
    expect(formatSentimentStateValue("positioning_state", "top_trader_long", "zh-CN")).toBe("大户偏多");
    expect(formatSentimentStateValue("leverage_regime", "long_buildup", "zh-CN")).toBe("多头建仓");
    expect(formatSentimentStateValue("flow_state", "aggressive_buying", "zh-CN")).toBe("买盘占优");
    expect(formatSentimentStateValue("flow_state", "balanced", "zh-CN")).toBe("常态");
    expect(formatSentimentStateValue("leverage_regime", "unknown", "zh-CN")).toBe("未判定");
  });

  it("maps to english when the report language asks for it", () => {
    expect(formatSentimentStateValue("crowding_state", "crowded_longs", "en-US")).toBe("Crowded longs");
    expect(formatSentimentStateValue("leverage_regime", "long_buildup", "en-US")).toBe("Long buildup");
  });

  it("passes unregistered values through instead of inventing a translation", () => {
    expect(formatSentimentStateValue("crowding_state", "some_future_value", "zh-CN")).toBe("some_future_value");
  });

  it("renders a missing value as unjudged rather than empty", () => {
    expect(formatSentimentStateValue("flow_state", undefined, "zh-CN")).toBe("未判定");
  });

  it("exposes the kind order the background card renders", () => {
    expect([...SENTIMENT_STATE_KINDS]).toEqual([
      "crowding_state",
      "positioning_state",
      "leverage_regime",
      "flow_state",
    ]);
  });

  it("labels the four kinds themselves bilingually", () => {
    expect(formatSentimentStateKind("leverage_regime", "zh-CN")).toBe("杠杆");
    expect(formatSentimentStateKind("leverage_regime", "en-US")).toBe("Leverage");
  });
});
