import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  CorrelationShiftSvgChart,
  OptionWallSvgChart,
  SessionFlowSvgChart,
  VolumeProfileSvgChart,
} from "./ResearchCharts";

describe("ResearchCharts", () => {
  it("renders native SVG volume profile bars with valid numeric widths from backend quote_volume/share_pct fields", () => {
    const { container } = render(
      <div>
        <VolumeProfileSvgChart
          data={{
            symbol: "BTCUSDT",
            timeframe: "1d",
            lookback_days: 180,
            bars_scanned: 180,
            status: "ok",
            start_at: null,
            end_at: null,
            poc_price: 62000,
            vah_price: 68000,
            val_price: 60000,
            current_price: 65000,
            current_in_lvn: false,
            hvn_bands: [],
            lvn_bands: [],
            buckets: [
              {
                price_low: 60000,
                price_high: 64000,
                price_mid: 62000,
                base_volume: 1200,
                quote_volume: 74400000,
                share_pct: 60,
                zone: "poc",
              },
              {
                price_low: 64000,
                price_high: 68000,
                price_mid: 66000,
                base_volume: 800,
                quote_volume: 52800000,
                share_pct: 40,
                zone: "hvn",
              },
            ],
          }}
        />
        <SessionFlowSvgChart
          data={{
            symbol: "BTCUSDT",
            timeframe: "1h",
            lookback_days: 30,
            bars_scanned: 720,
            taker_coverage_pct: 100,
            status: "ok",
            start_at: null,
            end_at: null,
            dominant_session: "美盘",
            dominant_side: "buy",
            sessions: [
              {
                session: "us",
                label: "美盘",
                utc_hours: "13-21",
                bars: 240,
                buy_base: 800,
                sell_base: 400,
                net_base: 400,
                net_quote: 26000000,
                buy_ratio: 0.667,
              },
            ],
          }}
        />
        <CorrelationShiftSvgChart
          items={[
            {
              asset_id: "^ndx",
              label: "NASDAQ 100",
              corr_recent_20d: 0.72,
              corr_baseline_120d: 0.35,
              shift: 0.37,
              drawdown_from_high_pct: -2.4,
            },
          ]}
        />
        <OptionWallSvgChart
          data={{
            currency: "BTC",
            status: "ok",
            captured_at: null,
            underlying_price: null,
            put_call_ratio: null,
            avg_mark_iv: null,
            total_call_oi: 2000,
            total_put_oi: 1500,
            strike_distribution: [],
            error_detail: null,
            top_call_strikes: [{ strike: 80000, call_oi: 1200, put_oi: 100, total_oi: 1300 }],
            top_put_strikes: [{ strike: 60000, call_oi: 50, put_oi: 1100, total_oi: 1150 }],
            major_expiries: [],
          }}
        />
      </div>,
    );

    const vpSvg = screen.getByRole("img", { name: "BTCUSDT 长周期筹码分布图" });
    expect(vpSvg.getAttribute("viewBox")).toBe("0 0 460 216");
    expect(vpSvg.textContent).toContain("62,000");
    expect(vpSvg.textContent).toContain("65,000");
    const rects = vpSvg.querySelectorAll("rect");
    expect(rects.length).toBe(2);
    for (const rect of rects) {
      const width = Number(rect.getAttribute("width"));
      expect(Number.isFinite(width)).toBe(true);
      expect(width).toBeGreaterThan(2);
    }
    expect(container.querySelectorAll("line").length).toBeGreaterThanOrEqual(1);
    const sfSvg = screen.getByRole("img", { name: "BTCUSDT 亚欧美时段主动净流图" });
    expect(sfSvg.getAttribute("viewBox")).toBe("0 0 460 216");
    expect(screen.getByRole("img", { name: "跨资产相关性迁移图" })).toBeTruthy();
    expect(screen.getByRole("img", { name: "BTC Deribit 期权持仓墙" })).toBeTruthy();
  });

  it("scales session flow bars honestly by buy_ratio deviation instead of exaggerating near-50% ratios", () => {
    render(
      <SessionFlowSvgChart
        data={{
          symbol: "BTCUSDT",
          timeframe: "1h",
          lookback_days: 30,
          bars_scanned: 720,
          taker_coverage_pct: 100,
          status: "ok",
          start_at: null,
          end_at: null,
          dominant_session: "亚盘",
          dominant_side: "balanced",
          sessions: [
            {
              session: "asia",
              label: "亚盘",
              utc_hours: "00:00-08:00",
              bars: 240,
              buy_base: 490,
              sell_base: 510,
              net_base: -20,
              net_quote: -1000000,
              buy_ratio: 0.49,
            },
          ],
        }}
      />,
    );
    const svg = screen.getByRole("img", { name: "BTCUSDT 亚欧美时段主动净流图" });
    const bar = svg.querySelector("rect");
    expect(bar).toBeTruthy();
    // 49% 仅偏离 50% 基准 1%，条宽应保持克制（远小于 104px 半宽）
    expect(Number(bar?.getAttribute("width"))).toBeLessThan(15);
  });

  it("shows honest region_restricted state for Deribit option wall", () => {
    render(
      <OptionWallSvgChart
        data={{
          currency: "BTC",
          status: "region_restricted",
          captured_at: null,
          underlying_price: null,
          put_call_ratio: null,
          avg_mark_iv: null,
          total_call_oi: 0,
          total_put_oi: 0,
          strike_distribution: [],
          error_detail: null,
          top_call_strikes: [],
          top_put_strikes: [],
          major_expiries: [],
        }}
      />,
    );
    expect(
      screen.getByText("Deribit 在当前出口节点受地区限制，切换至台湾或非受限欧洲节点后点击「刷新外部源」即可拉取。"),
    ).toBeTruthy();
  });
});
