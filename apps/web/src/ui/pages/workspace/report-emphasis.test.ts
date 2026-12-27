import { describe, expect, it } from "vitest";

import { parseEmphasis, stripEmphasis } from "@/ui/domains/report/report-emphasis-parse";

describe("报告正文内联强调解析", () => {
  it("parses the four closed markers into their kinds", () => {
    expect(parseEmphasis("**加粗**")).toEqual([{ text: "加粗", kind: "strong" }]);
    expect(parseEmphasis("++多头++")).toEqual([{ text: "多头", kind: "bull" }]);
    expect(parseEmphasis("--空头--")).toEqual([{ text: "空头", kind: "bear" }]);
    expect(parseEmphasis("!!警示!!")).toEqual([{ text: "警示", kind: "warn" }]);
  });

  it("keeps plain text as a single plain segment", () => {
    expect(parseEmphasis("没有任何标记的正文。")).toEqual([{ text: "没有任何标记的正文。", kind: "plain" }]);
  });

  it("splits mixed prose into alternating segments", () => {
    const segments = parseEmphasis("结论 **不破** 则延续，++资金面++确认。");
    expect(segments).toEqual([
      { text: "结论 ", kind: "plain" },
      { text: "不破", kind: "strong" },
      { text: " 则延续，", kind: "plain" },
      { text: "资金面", kind: "bull" },
      { text: "确认。", kind: "plain" },
    ]);
  });

  it("keeps the three tints in text order when they interleave", () => {
    const segments = parseEmphasis("--先空--，++再多++，!!最后警示!!");
    expect(segments).toEqual([
      { text: "先空", kind: "bear" },
      { text: "，", kind: "plain" },
      { text: "再多", kind: "bull" },
      { text: "，", kind: "plain" },
      { text: "最后警示", kind: "warn" },
    ]);
  });

  it("renders unclosed markers literally instead of guessing", () => {
    expect(parseEmphasis("**没闭合 和 ++没闭合")).toEqual([{ text: "**没闭合 和 ++没闭合", kind: "plain" }]);
  });

  it("lets a tint body contain its own delimiter character", () => {
    // 非贪婪 + 不跨行：金融正文里 `-`（价格区间）、`+`（涨跌号）是家常便饭——
    // 内文禁本组字符会把合法标记判成字面。
    expect(parseEmphasis("--入场带 86317.1193-87385.10 失守才作废--")).toEqual([
      { text: "入场带 86317.1193-87385.10 失守才作废", kind: "bear" },
    ]);
  });

  it("does not swallow the closing delimiter of a tint marker", () => {
    // 网关剥除与前端解析是同一条正则语义：`++四++` 的内文是"四"，不是"四+"。
    expect(parseEmphasis("++四++")).toEqual([{ text: "四", kind: "bull" }]);
  });

  it("treats the legacy brace markers as literal text ", () => {
    // 换表回归钉：旧花括号形态（含实机见过的对称包裹 `{!}文本{!}`）一律按字面——
    // 旧解析器会把两端误配成一整对、渲染出 `}文本{` 残片。
    expect(parseEmphasis("{!}背离与量能都不支持加码{!}")).toEqual([
      { text: "{!}背离与量能都不支持加码{!}", kind: "plain" },
    ]);
    expect(parseEmphasis("{+旧的多头标记+}")).toEqual([{ text: "{+旧的多头标记+}", kind: "plain" }]);
  });

  it("does not support nesting — the outer marker wins, the inner stays literal", () => {
    expect(parseEmphasis("**外层++内层++**")).toEqual([{ text: "外层++内层++", kind: "strong" }]);
  });

  it("parses hyphenated ranges inside bull emphasis and nested tint markers without duplicating text", () => {
    expect(parseEmphasis("++目标 65000--66000++，跌破 --63000-- 止损")).toEqual([
      { text: "目标 65000--66000", kind: "bull" },
      { text: "，跌破 ", kind: "plain" },
      { text: "63000", kind: "bear" },
      { text: " 止损", kind: "plain" },
    ]);
    expect(parseEmphasis("!!注意 --64500-- 破位!!")).toEqual([{ text: "注意 --64500-- 破位", kind: "warn" }]);
  });

  it("strips closed emphasis delimiters for plain-text single-line summaries while preserving price hyphens", () => {
    expect(stripEmphasis("反弹未进入**61074.86-62206.90**供应带前，--空头结构--谈不上被破坏。")).toBe(
      "反弹未进入61074.86-62206.90供应带前，空头结构谈不上被破坏。",
    );
    expect(stripEmphasis("++偏多确认++ 且 !!警惕回撤!!")).toBe("偏多确认 且 警惕回撤");
  });

  it("leaves English prose double-hyphen dashes untouched while still parsing tight bearish markers", () => {
    expect(parseEmphasis("Price -- neither bull nor bear -- holds above 64,500.")).toEqual([
      { text: "Price -- neither bull nor bear -- holds above 64,500.", kind: "plain" },
    ]);
    expect(parseEmphasis("Watch --97123.50-- and ---2.5%-- closely.")).toEqual([
      { text: "Watch ", kind: "plain" },
      { text: "97123.50", kind: "bear" },
      { text: " and ", kind: "plain" },
      { text: "-2.5%", kind: "bear" },
      { text: " closely.", kind: "plain" },
    ]);
  });
});
