import { useT } from "@/ui/lib/i18n/ui-language";

import type { SemanticTone } from "./research-labels";
import type {
  CrossAssetCorrelationItem,
  DeribitOptionWallSnapshot,
  SessionFlowSummary,
  VolumeProfileSummary,
} from "@/generated/gateway-response-contracts";

function clampMeterPct(value: number | null | undefined): number | null {
  if (value === null || value === undefined || !Number.isFinite(value)) return null;
  return Math.max(0, Math.min(100, value));
}

/** 四柱脉搏卡底行单色微比例条：无数据时保留淡轨道，确保四列基线齐平。 */
export function PulseMicroMeter({
  pct,
  centeredDelta,
  tone,
  showMidTick = false,
}: {
  pct?: number | null;
  centeredDelta?: number | null;
  tone: SemanticTone;
  showMidTick?: boolean;
}) {
  if (centeredDelta !== undefined) {
    const hasVal = centeredDelta !== null && Number.isFinite(centeredDelta);
    const clamped = hasVal ? Math.max(-0.2, Math.min(0.2, centeredDelta)) : 0;
    const widthPct = hasVal ? Math.max(4, (Math.abs(clamped) / 0.2) * 50) : 0;
    const leftPct = clamped >= 0 ? 50 : 50 - widthPct;
    return (
      <span className="research-pulse-meter" aria-hidden="true">
        <span className="research-pulse-meter__mid" />
        {hasVal ? (
          <span
            className={`research-pulse-meter__fill research-pulse-meter__fill--${tone}`}
            style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
          />
        ) : null}
      </span>
    );
  }
  const widthPct = clampMeterPct(pct);
  return (
    <span className="research-pulse-meter" aria-hidden="true">
      {showMidTick ? <span className="research-pulse-meter__mid" /> : null}
      {widthPct !== null ? (
        <span
          className={`research-pulse-meter__fill research-pulse-meter__fill--${tone}`}
          style={{ width: `${Math.max(3, widthPct)}%` }}
        />
      ) : null}
    </span>
  );
}

const CHART_VIEWBOX_WIDTH = 460;
const TWIN_CHART_HEIGHT = 216;
const TWIN_PLOT_TOP = 6;
const TWIN_PLOT_BOTTOM = 194;
const TWIN_LEGEND_Y = 211;

function formatChartPrice(value: number): string {
  if (!Number.isFinite(value)) return "--";
  const mag = Math.abs(value);
  if (mag >= 1000) return Math.round(value).toLocaleString();
  if (mag >= 100) return value.toLocaleString(undefined, { maximumFractionDigits: 1 });
  if (mag >= 1) return value.toLocaleString(undefined, { maximumFractionDigits: 2 });
  return value.toFixed(4).replace(/\.?0+$/, "");
}

export function VolumeProfileSvgChart({ data }: { data: VolumeProfileSummary }) {
  const t = useT();
  if (data.status !== "ok" || data.buckets.length === 0) {
    return <p className="research-chart__empty">{t("本地 K 线不足，暂无法绘制长周期筹码图。")}</p>;
  }
  const buckets = [...data.buckets].reverse();
  const bucketWeight = (b: VolumeProfileSummary["buckets"][number]) =>
    b.quote_volume > 0 ? b.quote_volume : b.share_pct > 0 ? b.share_pct : b.base_volume;
  const maxVol = Math.max(...buckets.map(bucketWeight), 1e-9);
  const width = CHART_VIEWBOX_WIDTH;
  const height = TWIN_CHART_HEIGHT;
  const plotH = TWIN_PLOT_BOTTOM - TWIN_PLOT_TOP;
  const rowStep = plotH / buckets.length;
  const barH = Math.max(3, Math.min(8, rowStep - 1.5));
  const labelW = 64;
  const plotW = width - labelW - 6;

  const isLvnPrice = (mid: number) => data.lvn_bands.some((z) => mid >= z.price_low && mid <= z.price_high);
  const highestPrice = buckets[0]?.price_high ?? 0;
  const lowestPrice = buckets[buckets.length - 1]?.price_low ?? 0;
  const priceSpan = highestPrice - lowestPrice;
  const currentY =
    data.current_price !== null &&
    data.current_price !== undefined &&
    priceSpan > 0 &&
    data.current_price >= lowestPrice &&
    data.current_price <= highestPrice
      ? TWIN_PLOT_TOP + ((highestPrice - data.current_price) / priceSpan) * plotH
      : null;

  return (
    <svg
      className="research-chart__svg"
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      aria-label={t("{symbol} 长周期筹码分布图", { symbol: data.symbol })}
    >
      {buckets.map((b, idx) => {
        const y = TWIN_PLOT_TOP + idx * rowStep;
        const barW = Math.max(3, (bucketWeight(b) / maxVol) * plotW);
        const isPoc =
          b.zone === "poc" ||
          (data.poc_price !== null &&
            data.poc_price !== undefined &&
            Math.abs(b.price_mid - data.poc_price) <= b.price_high - b.price_low);
        const inVa =
          b.zone === "hvn" ||
          (data.val_price !== null &&
            data.val_price !== undefined &&
            data.vah_price !== null &&
            data.vah_price !== undefined &&
            b.price_mid >= data.val_price &&
            b.price_mid <= data.vah_price);
        const lvn = b.zone === "lvn" || isLvnPrice(b.price_mid);
        const fill = isPoc
          ? "var(--color-primary)"
          : lvn
            ? "var(--warn)"
            : inVa
              ? "var(--brand-600)"
              : "var(--brand-300)";
        return (
          <g key={`${b.price_low}-${idx}`}>
            {idx % Math.max(1, Math.floor(buckets.length / 5)) === 0 ? (
              <text x={labelW - 8} y={y + rowStep * 0.72} textAnchor="end" className="research-chart__axis">
                {formatChartPrice(b.price_mid)}
              </text>
            ) : null}
            <rect x={labelW} y={y + (rowStep - barH) / 2} width={barW} height={barH} rx={1.5} fill={fill} />
          </g>
        );
      })}
      {currentY !== null ? (
        <line
          x1={labelW}
          y1={currentY}
          x2={width - 2}
          y2={currentY}
          stroke="var(--chart-down)"
          strokeWidth={1}
          strokeDasharray="3 3"
        />
      ) : null}
      <text x={labelW} y={TWIN_LEGEND_Y} className="research-chart__legend">
        {t("黑=POC · 深灰=70%价值区 · 琥珀=LVN真空")}
      </text>
      {data.current_price ? (
        <text x={width - 2} y={TWIN_LEGEND_Y} textAnchor="end" className="research-chart__legend">
          {t("现价 {price} · POC {poc}", {
            price: formatChartPrice(data.current_price),
            poc: data.poc_price ? formatChartPrice(data.poc_price) : "--",
          })}
        </text>
      ) : null}
    </svg>
  );
}

export function SessionFlowSvgChart({ data }: { data: SessionFlowSummary }) {
  const t = useT();
  if (data.status !== "ok" || data.sessions.length === 0) {
    return <p className="research-chart__empty">{t("本地主动买卖量不足，暂无法绘制时段拆解图。")}</p>;
  }
  const width = CHART_VIEWBOX_WIDTH;
  const height = TWIN_CHART_HEIGHT;
  const plotH = TWIN_PLOT_BOTTOM - TWIN_PLOT_TOP;
  const rowStep = plotH / Math.max(data.sessions.length, 1);
  const plotLeft = 186;
  const plotRight = 406;
  const centerX = (plotLeft + plotRight) / 2;
  const halfW = (plotRight - plotLeft) / 2 - 4;
  const maxDev = Math.max(0.15, ...data.sessions.map((row) => Math.abs((row.buy_ratio ?? 0.5) - 0.5)));

  return (
    <svg
      className="research-chart__svg"
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      aria-label={t("{symbol} 亚欧美时段主动净流图", { symbol: data.symbol })}
    >
      <line
        x1={centerX}
        y1={TWIN_PLOT_TOP + 4}
        x2={centerX}
        y2={TWIN_PLOT_BOTTOM - 4}
        stroke="var(--line)"
        strokeWidth={1}
      />
      {data.sessions.map((row, idx) => {
        const midY = TWIN_PLOT_TOP + (idx + 0.5) * rowStep;
        const deviation = (row.buy_ratio ?? 0.5) - 0.5;
        const barW = Math.max(2, (Math.abs(deviation) / maxDev) * halfW);
        const positive = deviation >= 0;
        const x = positive ? centerX : centerX - barW;
        const pct =
          row.buy_ratio !== null && row.buy_ratio !== undefined ? `${(row.buy_ratio * 100).toFixed(1)}%` : "--";
        return (
          <g key={row.session}>
            <text x={2} y={midY + 4} className="research-chart__axis">
              {row.label} ({row.utc_hours})
            </text>
            <line
              x1={plotLeft}
              y1={midY}
              x2={plotRight}
              y2={midY}
              stroke="var(--surface-border-faint)"
              strokeWidth={1}
            />
            <rect
              x={x}
              y={midY - 4}
              width={barW}
              height={8}
              rx={2}
              fill={positive ? "var(--chart-up)" : "var(--chart-down)"}
            />
            <text x={width - 2} y={midY + 4} textAnchor="end" className="research-chart__axis">
              {pct}
            </text>
          </g>
        );
      })}
      <text x={centerX} y={TWIN_LEGEND_Y} textAnchor="middle" className="research-chart__legend">
        {t("卖压 ← 50% 均衡 → 买盘")}
      </text>
    </svg>
  );
}

export function CorrelationShiftSvgChart({ items }: { items: CrossAssetCorrelationItem[] }) {
  const t = useT();
  const valid = items.filter((item) => item.corr_recent_20d !== null && item.corr_recent_20d !== undefined);
  if (valid.length === 0) {
    return <p className="research-chart__empty">{t("尚未同步外部跨资产日线，同步宏观后自动绘制。")}</p>;
  }
  const width = CHART_VIEWBOX_WIDTH;
  const rowH = 30;
  const height = valid.length * rowH + 22;
  const leftX = 144;
  const plotW = 260;
  const mapX = (v: number) => leftX + ((Math.max(-1, Math.min(1, v)) + 1) / 2) * plotW;

  return (
    <svg
      className="research-chart__svg"
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      aria-label={t("跨资产相关性迁移图")}
    >
      <line x1={mapX(0)} y1={4} x2={mapX(0)} y2={height - 18} stroke="var(--line)" strokeDasharray="2 2" />
      {valid.map((item, idx) => {
        const y = 14 + idx * rowH;
        const r20 = item.corr_recent_20d ?? 0;
        const r120 = item.corr_baseline_120d ?? r20;
        const x20 = mapX(r20);
        const x120 = mapX(r120);
        return (
          <g key={item.asset_id}>
            <text x={2} y={y + 4} className="research-chart__axis">
              {item.label}
            </text>
            <line x1={leftX} y1={y} x2={leftX + plotW} y2={y} stroke="var(--surface-border-faint)" strokeWidth={1} />
            <line x1={x120} y1={y} x2={x20} y2={y} stroke="var(--brand-600)" strokeWidth={2} />
            <circle cx={x120} cy={y} r={3.5} fill="var(--brand-300)" />
            <circle cx={x20} cy={y} r={4.5} fill={Math.abs(r20) >= 0.5 ? "var(--warn)" : "var(--color-primary)"} />
            <text x={width - 2} y={y + 4} textAnchor="end" className="research-chart__axis">
              {r20 >= 0 ? `+${r20.toFixed(2)}` : r20.toFixed(2)}
            </text>
          </g>
        );
      })}
      <text x={leftX} y={height - 3} className="research-chart__legend">
        -1.0
      </text>
      <text x={mapX(0)} y={height - 3} textAnchor="middle" className="research-chart__legend">
        0
      </text>
      <text x={leftX + plotW} y={height - 3} textAnchor="end" className="research-chart__legend">
        +1.0 (120D → 20D)
      </text>
    </svg>
  );
}

export function OptionWallSvgChart({ data }: { data: DeribitOptionWallSnapshot }) {
  const t = useT();
  const merged = new Map<number, { strike: number; call_oi: number; put_oi: number }>();
  for (const w of [...data.top_put_strikes, ...data.top_call_strikes]) {
    const existing = merged.get(w.strike);
    if (existing) {
      existing.call_oi = Math.max(existing.call_oi, w.call_oi);
      existing.put_oi = Math.max(existing.put_oi, w.put_oi);
    } else {
      merged.set(w.strike, { strike: w.strike, call_oi: w.call_oi, put_oi: w.put_oi });
    }
  }
  const rows = [...merged.values()].sort((a, b) => b.strike - a.strike).slice(0, 6);
  if (rows.length === 0) {
    return (
      <p className="research-chart__empty">
        {data.status === "region_restricted"
          ? t("Deribit 在当前出口节点受地区限制，切换至台湾或非受限欧洲节点后点击「刷新外部源」即可拉取。")
          : t("暂无 Deribit 期权持仓缓存，同步宏观后自动获取。")}
      </p>
    );
  }
  const maxOi = Math.max(...rows.map((r) => Math.max(r.call_oi, r.put_oi)), 1);
  const width = CHART_VIEWBOX_WIDTH;
  const rowH = 26;
  const height = rows.length * rowH + 26;
  const centerX = 216;
  const halfW = 114;

  return (
    <svg
      className="research-chart__svg"
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      aria-label={t("{currency} Deribit 期权持仓墙", { currency: data.currency })}
    >
      <line x1={centerX} y1={6} x2={centerX} y2={height - 20} stroke="var(--line)" strokeWidth={1} />
      {rows.map((row, idx) => {
        const y = 8 + idx * rowH;
        const putW = (row.put_oi / maxOi) * halfW;
        const callW = (row.call_oi / maxOi) * halfW;
        return (
          <g key={row.strike}>
            <text x={2} y={y + 12} className="research-chart__axis">
              {row.strike.toLocaleString()}
            </text>
            <rect x={centerX - putW} y={y + 5} width={Math.max(1, putW)} height={7} rx={2} fill="var(--chart-down)" />
            <rect x={centerX} y={y + 5} width={Math.max(1, callW)} height={7} rx={2} fill="var(--chart-up)" />
            <text x={width - 2} y={y + 12} textAnchor="end" className="research-chart__axis">
              P {Math.round(row.put_oi).toLocaleString()} / C {Math.round(row.call_oi).toLocaleString()}
            </text>
          </g>
        );
      })}
      <text x={centerX} y={height - 4} textAnchor="middle" className="research-chart__legend">
        {t("看跌 Put ← 持仓量 → 看涨 Call")}
      </text>
    </svg>
  );
}
