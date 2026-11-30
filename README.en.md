# Prophex

English | [简体中文](README.md)

![License](https://img.shields.io/badge/license-Apache--2.0-blue)
![Platform](https://img.shields.io/badge/platform-Windows%20x64-lightgrey)
![Node](https://img.shields.io/badge/node-%3E%3D20-339933)
![Status](https://img.shields.io/badge/status-beta-orange)

**A local-first discretionary trading analysis workstation.** Charting, drawing, deterministic structure recognition, AI analysis, and traceable reports live on one machine; it never connects to a trading account or places orders.

![Prophex](.github/assets/readme/hero.jpg)

> **Quick start**: `pnpm install` → `pnpm local:start` → open <http://127.0.0.1:18432>. Windows x64 · Node.js 20+ · single-user local runtime.

## What it is / What it isn't

Prophex is for discretionary traders who want to make their own decisions:

- charting and drawing share one canvas; drawings become structured analysis input and also feed plan generation and RR calculation;
- indicators, structures, patterns, and divergences are computed locally by explicit rules;
- multi-persona analysis lays out facts, arguments, counterpoints, and invalidation paths in a traceable report;
- market data, reports, tasks, settings, and keys stay on your machine.

It is not:

- an automated trading bot or exchange account connector;
- investment advice, a return promise, or a signal subscription;
- a cloud multi-user platform; the current release is Windows x64, single-user, local-only.

## At a glance

| Item | Current scope |
|---|---|
| OS | Windows 10/11 x64 |
| Market data | Binance USDⓈ-M perpetuals as the primary market; public spot candles for the same analysis window as a cross-check |
| Timeframes | 15m / 30m / 1h / 2h / 4h / 6h / 8h / 12h / 1d / 3d / 1w |
| Canvas | 35 technical indicators and 20 hand-drawn asset kinds (including Fibonacci, Elliott, harmonics, and anchored VWAP) |
| Model | Your own DeepSeek API key; model name and endpoint are editable |
| Execution | None; research and alerts only, with no trading-account connection |
| Users | Single local user; no accounts or cloud sync |
| Storage | SQLite business database plus per-symbol market databases under `.runtime/local-state/` |
| License | Apache-2.0, see [`LICENSE`](LICENSE) |

## Features

- **Canvas**: candlesticks, indicators, and 20 hand-drawn asset kinds including anchored VWAP; drag the right padding out to 80%, and the last position is remembered. Visible canvas assets become structured analysis context.
- **Recognition**: trendlines and channels, horizontal support/resistance and role flips, POC and high-volume bands, AVWAP retests, range boxes, Fibonacci, classic patterns, 8 harmonic families, squeezes, divergences, and key-level candle signals.
- **Analysis**: four style presets or a custom indicator plan, combining deterministic structure, volume profile, spot/perp order flow, and the canvas snapshot.
- **Reports**: final verdict, semantic order ticket, four-chapter causal memo, price ladder, live-path verification, quality warnings, and provenance; export to HTML or Markdown.
- **Chat**: ask about the current report, recognized structures, and the canvas; optional web search and fetch.
- **Alerts**: intraday touch and close confirmation, Web Audio sounds, and browser notifications; events that crossed while the gateway was down are labeled honestly.
- **Local-first**: business data and keys stay on your machine; there is no telemetry.

## Workflow

Recognition → Analysis → Report → Chat: one local chain, with no need to move data to another service.

![Three-column workspace](.github/assets/readme/workspace.jpg)

*Three-column workspace: watchlist, chart, and research dock; the right-hand tabs follow Recognition → Analysis → Report → Chat.*

<table>
  <tr>
    <td width="33%"><a href=".github/assets/readme/workflow-analysis.jpg"><img src=".github/assets/readme/workflow-analysis.jpg" alt="Analysis" width="100%"></a><br><sub>Analysis: indicator plan, position inputs, and the eight-step pipeline</sub></td>
    <td width="33%"><a href=".github/assets/readme/report.jpg"><img src=".github/assets/readme/report.jpg" alt="Report" width="100%"></a><br><sub>Report: final verdict, execution plan, and traceable body</sub></td>
    <td width="33%"><a href=".github/assets/readme/workflow-chat.jpg"><img src=".github/assets/readme/workflow-chat.jpg" alt="Chat" width="100%"></a><br><sub>Chat: ask follow-ups against the report and structures</sub></td>
  </tr>
</table>

*The UI is shown in Chinese and is also available in English from Settings.*

## The canvas is the analysis input

Every mark on the chart is part of the evidence, not decoration.

- **All 20 hand-drawn asset kinds can go in**: horizontal and vertical lines, trend lines, rays, parallel channels, rectangles, Fibonacci retracements and extensions, harmonics, pattern outlines, Gann and Fibonacci fans, Elliott impulses and corrections, anchored VWAP, measurements, text, arrows, markers, and risk/reward boxes.
- **A structured snapshot, not a screenshot**: each asset carries its kind, current anchors, and your note. Fibonacci ratios and geometry readouts computed from those anchors travel in separate blocks, so the report distinguishes what you drew from what the system calculated.
- **Visibility is the boundary**: hidden layers, assets restricted to other timeframes, and assets outside the analysis window are not sent; hiding all layers omits the block entirely. Analysis roles share one snapshot (the sentiment role does not read the canvas).
- **Feeds deterministic candidates**: risk/reward boxes, rectangles, horizontal lines, and anchored VWAP also produce canvas plan candidates that go through grading, structure penalties, and RR calculation; other assets serve as context for the multi-role analysis.
- **Traceable and read-only**: the report's data detail lists each canvas asset, its readout, and the roles that cited it. Analysis never rewrites your layers, and chat can ask about the canvas too.

## Requirements

- Windows x64
- Node.js 20 or newer (used for on-demand frontend builds in source mode; no prebuilt installer is provided in this repository)
- pnpm 10 (for the one-time frontend dependency install; Node.js ships Corepack, enable it with `corepack enable`)
- Internet access on first launch (to fetch market data and call the model); offline you can still view cached market data, but analysis is unavailable
- No Python installation needed: the repository ships a Windows CPython runtime and an offline wheelhouse

## Install and start

1. Unzip or clone the repository into a writable directory.
2. Install frontend dependencies once:

   ```powershell
   pnpm install
   ```

   `Start Prophex.cmd` does not run this step for you; the first frontend build fails without `node_modules`.

3. Start the app: double-click `Start Prophex.cmd`, or run this from the repository root:

   ```powershell
   pnpm local:start
   ```

4. Open <http://127.0.0.1:18432>. The UI and API share the same origin and are served by the gateway; the frontend carries the local token automatically.

`Start Prophex.cmd` checks the Node.js version and availability, prepares the managed Python environment, builds the frontend when needed, and starts the gateway. It skips rebuilding when the frontend artifacts are unchanged.

## First configuration

Open Settings in the left sidebar:

1. **Model**: enter your DeepSeek API key; adjust the model name or endpoint if needed, then click **Test connection**.
2. **Output language**: Chinese or English. It controls the UI, report body, and analysis prompts. New reports generate deterministic text (signal evidence, quality items, canvas readouts) in that language; saved reports keep the language they were generated in and are never translated or rewritten.
3. **Market data**: Binance public endpoints are used by default (USDⓈ-M perpetuals as the primary market, plus public spot candles for the same analysis window as a cross-check); no API key is required.
4. **Data**: inspect coverage, download historical candles per symbol, and sync the recent ~20 days of derivatives baseline.

Keys are stored only in the local state directory and protected by the local token; the UI never echoes plaintext.

## Interface

- **Left rail**: watchlist (with local price-alert status dots), symbol search, add/remove; drag rows to reorder (or focus a row and press Alt+↑/↓).
- **Center**: candlestick chart, timeframe switch, indicators, drawing tools (including anchored VWAP), local price alerts (intraday touch and close confirmation, Web Audio synthesized sounds, browser notification permission; out-of-range events during downtime are labeled honestly after restart), and report plan-level preview overlays. Drag the right padding out to 80%; the last position is remembered.
- **Research dock on the right** (defaults to the Analysis tab):
  - **Recognition**: deterministic scans of closed local candles for trendlines and parallel channels, horizontal key support/resistance and role flips, the volume point of control (POC) and high-volume bands, swing-extreme anchored VWAP retests, range boxes, major-swing Fibonacci retracements, classic chart patterns (triangles/wedges/flags, double tops and bottoms, head-and-shoulders, 8 standard harmonic families with projected reversal zones), BOLL/KC volatility squeezes and releases, regular and hidden-with-trend divergences, and key-level candle signals. It does not pollute the canvas by default: hover or click for dashed previews, pin a group preview, push all timeframes to the chart in one click, or bring a structure into chat.
  - **Analysis**: choose a timeframe, an indicator plan (four style presets or a custom plan decoupled from the chart, with one-click import from the current chart and a zero-indicator naked-K option), a reference report, and position inputs; then run a full analysis combining deterministic structure confluence, volume profile, and spot/perp order flow. When it finishes, the UI switches to the Report tab and shows the new report.
  - **Report**: click a card to preview that report's plan levels on the chart; click **Open** for the full buy-side tactical report — a two-panel final verdict, a three-cell semantic order ticket (with structure-deduction evidence and one-click price alerts), a four-chapter causal memo with inline semantic emphasis, a vertical price ladder, live-path verification against closed local candles, volume profile and market readouts, and collapsible quality warnings and provenance audit. Export a standalone HTML file or plain-text Markdown.
  - **Chat**: ask questions about the current report, recognized structures, and the canvas.

Drawings belong to you: analysis reads only the visible canvas assets and never rewrites your layers. See “The canvas is the analysis input” above for what the model receives and how visibility is bounded.

## Architecture

```mermaid
flowchart LR
  UI["Browser UI<br/>React 19 + KLineCharts"] <-->|HTTP / WebSocket<br/>local token| GW["Local Gateway<br/>FastAPI"]
  GW <--> DB[("Business DB<br/>SQLite")]
  GW <--> MD[("Market DBs<br/>one file per symbol")]
  GW <-->|REST / WebSocket| BN["Binance<br/>public market data"]
  GW <-->|HTTPS| LLM["Configured model service<br/>DeepSeek-compatible"]
```

Local-first boundary: the browser only talks to the gateway; the business database, market databases, local token, and encryption key live under `.runtime/local-state/`; business data is never written to a cloud service, and there is no telemetry.

## Data and backup

Default state directory: `.runtime/local-state/`

| Content | Location |
|---|---|
| Business database (settings, reports, tasks, canvas, price alerts, watchlist, UI preferences) | `prophex.db` |
| Market data (one file per symbol: candles, coverage ledger/upstream-empty facts, derivatives history/snapshots) | `market-data/<SYMBOL>.db` |
| Chat attachments | `chat-attachments/` |
| Local access token | `.token` |
| Settings encryption key | `encryption.key` |
| Gateway structured logs | `gateway.log`, `gateway-stdout.log` |
| Pre-migration backups | `prophex.db.bak-v1` … `prophex.db.bak-v3` |

**Backup**: stop Prophex first, then copy the entire `.runtime/local-state/`. Copying only `prophex.db` loses market caches; omitting `encryption.key` makes saved model keys undecryptable, so you will have to enter them again. Chart indicators, layer visibility, right padding, chat tabs, and the workspace symbol/timeframe also live in this business database, so back up the whole directory; the browser does not keep a second copy. Pre-migration backups are created only during schema upgrades, not periodically.

**Restore**: stop Prophex, overwrite `.runtime/local-state/` with the backup, then start again.

## Daily operations

| Action | Entry |
|---|---|
| Start | `Start Prophex.cmd` or `pnpm local:start` |
| Stop | `pnpm local:stop` |
| Status | `pnpm local:status` |
| Diagnostics | `pnpm local:doctor` |

Use these entries to stop the app; do not kill the process directly. The gateway needs to close tasks and databases before exit.

## Common states

- **Market data unavailable**: the upstream request timed out or was rate-limited. If cached candles exist locally, the canvas still renders and labels the cache source; if not, the UI explains the reason and offers a retry, and analysis waits for live market data to recover.
- **Proxy required (Clash / VPN)**: the gateway uses only the Windows system proxy or the `HTTPS_PROXY` / `ALL_PROXY` environment variables; there is no in-app proxy setting. Start order no longer matters: you can start Prophex first and Clash later. Click **Retry connection** in the UI to re-read the system proxy and rebuild all upstream connections for market data, models, chat, and search. A rate-limit message means the same egress is still cooling down; switch egress and reconnect to clear the wait.
- **Model not configured / test failed**: check the API key, endpoint, and network; keys stay on the local machine.
- **UI will not open**: run `pnpm local:status` first to confirm the gateway is running, then check `.runtime/local-state/gateway-stdout.log`.
- **Port in use**: the default is 18432 (UI and API on the same origin); `pnpm dev` uses 5174 separately. Close the program using the port and retry.

## Build from source

```powershell
pnpm install
pnpm --filter web build     # full frontend build, including type checking
pnpm local:start            # build on demand and start the full app
pnpm check                  # 15-stage quality gate
```

Repository layout:

```text
apps/web        React 19 + TypeScript + Vite + KLineCharts
apps/gateway    FastAPI + SQLite + Binance/DeepSeek clients
scripts         contracts / gates / runtime / licenses
vendor          bundled Python runtime and offline wheelhouse
notices         full third-party license texts
```

## Distribution contents

When distributing the source, keep:

- `apps/`, `scripts/`, `vendor/`
- `package.json`, `pnpm-lock.yaml`, `pnpm-workspace.yaml`
- Product documentation: `README.md`, `README.en.md`, `AGENTS.md`, `apps/gateway/README.md`, `apps/web/README.md`, `apps/gateway/tests/samples/README.md`
- `Start Prophex.cmd`
- `.github/assets/readme/` (README images)
- `LICENSE`, `THIRD_PARTY_NOTICES.md`, `notices/`

Do not distribute: `.runtime/` (local data and logs), `node_modules/`, `备用-不清理/`, or build caches.

## Privacy and boundaries

- Market-data requests go to Binance; analysis and chat requests go to the model service you configure. In a web-enabled chat, search queries and target URLs are executed by that model service; nothing else is sent externally, and there is no telemetry.
- API keys are stored only in the local state directory, never in logs or frontend artifacts.
- The app does not place orders or connect to trading accounts; all trading decisions and execution are yours.

## Project status

`0.1.0` Beta. The current release is Windows x64, single-user, and local-only. Market data is Binance USDⓈ-M perpetuals, and there is no exchange execution. Interfaces and database schemas may still change before 1.0; back up `.runtime/local-state/` before upgrading.

## Contributing

Issues and pull requests are welcome. Before submitting:

1. Use Windows x64, Node.js 20+, and pnpm 10, and run `pnpm install`;
2. run the relevant domain tests, and run the full `pnpm check` for cross-end or boundary changes;
3. follow the module boundaries, code hygiene, and documentation rules in [`AGENTS.md`](AGENTS.md);
4. never commit `.runtime/`, keys, personal data, or large files unrelated to this repository.

If you use AI assistance, disclose it in the PR description and make sure you understand and have reviewed the generated code.

## Security

Report security problems privately through the repository's **Security → Advisories → Report a vulnerability** flow, not in a public issue. Include the affected version, reproduction steps, and actual impact, and remove keys and personal data first. Only the latest version is supported.

## Sponsor

If Prophex helps you, you can scan the sponsor QR codes under **Settings → About** in the app. Sponsorship does not affect any feature, and the Apache-2.0 license stays the same.

## Disclaimer

Prophex is a research and analysis tool. It is not investment advice and promises no returns. It does not connect to trading accounts or place orders. Trading involves substantial risk; all decisions and execution are your own responsibility. The software is provided "as is" under Apache-2.0.

## License

Apache-2.0. Third-party licenses and notices are in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) and [`notices/`](notices/).
