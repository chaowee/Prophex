<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/readme/logo-for-dark.png">
    <img src=".github/assets/readme/logo-for-light.png" alt="Prophex" width="360">
  </picture>
</h1>

<p align="center">English | <a href="README.md">简体中文</a></p>

<p align="center">
  <a href="https://github.com/chaowee/Prophex/actions/workflows/quality-gates.yml"><img src="https://github.com/chaowee/Prophex/actions/workflows/quality-gates.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="https://github.com/chaowee/Prophex/releases"><img src="https://img.shields.io/github/v/release/chaowee/Prophex" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="License"></a>
  <img src="https://img.shields.io/badge/platform-Windows%20x64-lightgrey" alt="Platform">
  <img src="https://img.shields.io/badge/node-%3E%3D20-339933" alt="Node">
  <img src="https://img.shields.io/badge/status-beta-orange" alt="Status">
</p>

<p><strong>A chart-native, local-first discretionary trading analysis workstation.</strong><br>
Charting, drawing, deterministic structure recognition, AI analysis, and traceable reports live on one machine;<br>
it never connects to a trading account or places orders.</p>

<p><strong>Quick start</strong>: <code>pnpm install</code> → <code>pnpm local:start</code> → open <a href="http://127.0.0.1:18432">http://127.0.0.1:18432</a>. Windows x64 · Node.js 20+</p>

[Why Prophex](#why-prophex) · [Features](#features) · [Interface](#interface) · [Workflow](#workflow) · [Architecture](#architecture) · [Install](#install-and-start) · [Privacy](#privacy-and-boundaries)

## What it is / What it isn't

Prophex is for discretionary traders who make their own decisions:

- charting and drawing share one canvas; hand-drawn content becomes structured analysis input;
- indicators, structures, patterns, and divergences are computed locally by explicit rules;
- multi-role analysis turns facts, arguments, counter-evidence, and invalidation paths into a traceable report;
- market data, reports, tasks, settings, and keys stay on your machine.

It is not:

- an automated trading bot or exchange account connector;
- a strategy backtesting, parameter optimization, or quant factor-mining platform;
- investment advice, a return promise, or a signal subscription;
- a cloud multi-user platform.

## At a glance

| Item | Current scope |
|---|---|
| OS | Windows 10/11 x64 |
| Market data | Binance USDⓈ-M perpetuals as the primary market; public spot candles for the same analysis window as a cross-check |
| Timeframes | 15m / 30m / 1h / 2h / 4h / 6h / 8h / 12h / 1d / 3d / 1w |
| Canvas | 35 technical indicators and 20 hand-drawn asset kinds (including Fibonacci, Elliott, harmonics, and anchored VWAP) |
| Model | Your own model API key, DeepSeek-compatible by default; model name and endpoint are editable |
| Execution | None; research and alerts only, with no trading-account connection |
| Users | Single local user; no accounts or cloud sync |
| Storage | SQLite business database plus per-symbol market databases under `.runtime/local-state/` |
| License | Apache-2.0, see [`LICENSE`](LICENSE) |

## Features

- **Canvas**: candlesticks, 35 technical indicators, and 20 hand-drawn asset kinds including anchored VWAP; hand-drawn content becomes structured analysis input.
- **Recognition**: deterministic scans of closed local candles for trends and channels, horizontal support/resistance and role flips, POC, 70% value areas, and high-volume bands, AVWAP retests, range boxes, Fibonacci, classic patterns, 8 harmonic families, squeezes, divergences, and key-level signals.
- **Analysis**: four style presets or a custom indicator plan, combining deterministic structure, volume profile, spot/perp order flow, and the canvas snapshot.
- **Reports**: two-panel final verdict, execution plan, four-chapter analysis memo, price ladder, post-hoc path verification, quality warnings, and provenance; export to HTML or Markdown.
- **Chat**: ask about the current report, recognized structures, and the canvas; optional web search and fetch.
- **Alerts**: intraday touch and close confirmation, Web Audio sounds, and browser notifications; events that crossed while the gateway was down are clearly labeled.

## Why Prophex

This compares **common product shapes**, not specific products; Prophex makes no claim about any particular tool's fit.

| Dimension | Cloud trading bot | General AI chat | Traditional charting terminal | **Prophex** |
|---|---|---|---|---|
| Data and keys | Uploaded to the cloud or exchange | Conversation content uploaded | Local or cloud | **Stay on your machine** |
| Execution | Places orders automatically | None | Manual orders | **No account connection, no orders** |
| How charts enter analysis | Indicators and strategy parameters | Screenshots or text | Human reads the chart | **Drawings become structured input** |
| Analysis | Fixed strategy / backtest | General conversation | Indicators and drawing | **Deterministic structure + multi-role AI** |
| Inspectability | Varies by product | Model and prompts are not visible | Indicators visible, product closed | **Rules, prompts, and gates are open source** |
| Output | Orders / equity curve | Chat conclusions | Charts and annotations | **Traceable report + price ladder + post-hoc verification** |
| Runtime | Server / cloud | Browser | Desktop / web | **Single local user on Windows** |

The difference is not "more features"; it is **where the data lives, how the chart enters analysis, and whether the result can be traced back**: every mark you draw is a structured fact, the model and the rules see the same snapshot, and the report can be traced to specific assets and readouts. Internally, facts, interpretation, and decision are separated: indicators and price levels are computed locally, the model argues only within those facts, and every plan anchor must come from a system-computed level. When evidence is insufficient, the plan is downgraded to watch; a failed audit marks the report as partial.

## Workflow

Recognition → Analysis → Report → Chat: one local chain, with no need to move data to another service.

![Three-column workspace](.github/assets/readme/en/workspace.jpg)

<p align="center"><em>Three-column workspace: watchlist, chart, and research dock; the right-hand tabs follow Recognition → Analysis → Report → Chat.</em></p>

<table>
  <tr>
    <td width="33%" align="center"><a href=".github/assets/readme/en/workflow-analysis.jpg"><img src=".github/assets/readme/en/workflow-analysis.jpg" alt="Analysis" width="100%"></a><br><sub>Analysis: indicator plan, position inputs, and start state</sub></td>
    <td width="33%" align="center"><a href=".github/assets/readme/en/report.jpg"><img src=".github/assets/readme/en/report.jpg" alt="Report" width="100%"></a><br><sub>Report: plan projection, history, and one-click preview</sub></td>
    <td width="33%" align="center"><a href=".github/assets/readme/en/workflow-chat.jpg"><img src=".github/assets/readme/en/workflow-chat.jpg" alt="Chat" width="100%"></a><br><sub>Chat: ask follow-ups against the report and structures</sub></td>
  </tr>
</table>

<a href=".github/assets/readme/en/report-body.jpg"><img src=".github/assets/readme/en/report-body.jpg" alt="Report body" width="100%"></a>

<p align="center"><em>Report body: final verdict, execution plans, the four-chapter memo, and data provenance; exportable as HTML or Markdown.</em></p>

## The canvas is the analysis input

Every mark on the chart is part of the evidence, not decoration.

- **All 20 hand-drawn asset kinds can enter analysis**: horizontal and vertical lines, trend lines, rays, parallel channels, rectangles, Fibonacci retracements and extensions, harmonics, pattern outlines, Gann and Fibonacci fans, Elliott impulses and corrections, anchored VWAP, measurements, text, arrows, markers, and risk/reward boxes.
- **The model receives a structured snapshot, not a screenshot**: each asset carries its kind, current anchors, and your note. Fibonacci ratios and geometry readouts computed from those anchors travel in separate blocks, so the report distinguishes what you drew from what the system calculated.
- **Only visible assets enter analysis**: hidden layers, assets restricted to other timeframes, and assets outside the analysis window are not sent; hiding all layers omits the block entirely. Analysis shares one canvas snapshot.
- **Some assets also produce candidate plans**: risk/reward boxes, rectangles, horizontal lines, and anchored VWAP feed candidate plans, grading, and RR calculation; other assets serve as analysis context.
- **Traceable and read-only**: the report's data detail lists each canvas asset, its readout, and the roles that cited it. Analysis never rewrites your layers, and chat can ask about the canvas too.

## Requirements

- Windows x64
- Node.js 20 or newer (used for on-demand frontend builds in source mode; no prebuilt installer is provided in this repository)
- pnpm 10 (for the one-time frontend dependency install; Node.js ships Corepack, enable it with `corepack enable`)
- Internet access is required on first launch (to fetch market data and call the model); offline you can still view cached market data, but analysis is unavailable
- No Python installation needed: the first launch downloads and verifies a pinned Windows CPython runtime and offline wheelhouse (~48 MB, one time); you can also run `pnpm runtime:fetch` in advance

## Install and start

1. Unzip or clone the repository into a writable directory.
2. Install frontend dependencies once:

   ```powershell
   pnpm install
   ```

   This step is not run automatically by `Start Prophex.cmd`; the first frontend build fails without `node_modules`.

3. Start the app: double-click `Start Prophex.cmd`, or run this from the repository root:

   ```powershell
   pnpm local:start
   ```

   The first launch downloads and verifies the runtime (~48 MB, one time); you can also run `pnpm runtime:fetch` beforehand.

4. Open <http://127.0.0.1:18432>. The UI and API share the same origin and are served by the gateway; the frontend carries the local token automatically.

`Start Prophex.cmd` checks the Node.js version and availability, prepares the managed Python environment, builds the frontend when needed, and starts the gateway. It skips rebuilding when the frontend artifacts are unchanged.

## First configuration

Open Settings in the left sidebar:

1. **Model**: enter your model API key; adjust the model name or endpoint if needed, then click **Test connection**. DeepSeek-compatible endpoints are used by default.
2. **Output language**: Chinese or English. It controls the UI and report text. New reports generate deterministic text (signal evidence, quality items, canvas readouts) in that language; saved reports keep the language they were generated in and are never translated or rewritten.
3. **Market data**: Binance public endpoints are used by default (USDⓈ-M perpetuals as the primary market, plus public spot candles for the same analysis window as a cross-check); no API key is required.
4. **Data**: inspect coverage, download historical candles per symbol, and sync the recent ~20 days of derivatives baseline.

Keys are stored only in the local state directory and protected by the local access token; the UI never echoes plaintext.

## Interface

- **Left rail**: watchlist (with local price-alert status dots), symbol search, add/remove; drag rows to reorder (or focus a row and press Alt+↑/↓).
- **Center**: candlestick chart, timeframe switch, indicators, drawing tools (including anchored VWAP), local price alerts, and report plan-level preview overlays. Alerts support intraday touch and close confirmation, Web Audio sounds, and browser notifications; out-of-range events during downtime are clearly labeled after restart.
- **Research dock on the right** (defaults to the Analysis tab):
  - **Recognition**: deterministic scans of closed local candles for trendlines and channels, horizontal support/resistance and role flips, POC, 70% value areas, and high-volume bands, AVWAP retests, range boxes, Fibonacci, classic patterns, 8 harmonic families, squeezes, divergences, and key-level signals. It does not pollute the canvas by default: hover or click for dashed previews, pin a group preview, push all timeframes to the chart in one click, or bring a structure into chat.
  - **Analysis**: choose a timeframe, an indicator plan (four style presets or a custom plan, importable from the current chart, plus a zero-indicator naked-K option), a reference report, and position inputs; combine deterministic structure, volume profile, spot/perp order flow, and the canvas snapshot. When it finishes, the UI switches to the Report tab.
  - **Report**: click a card to preview its plan levels on the chart; click **Open** for the full report view with a two-panel final verdict, an execution plan (entry / invalidation / targets, with structure deductions and one-click price alerts), a four-chapter analysis memo, a price ladder, post-hoc path verification, volume profile and market readouts, and collapsible quality warnings and provenance. Export a standalone HTML file or plain-text Markdown.
  - **Chat**: ask questions about the current report, recognized structures, and the canvas.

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

**Backup**: stop Prophex first, then copy the entire `.runtime/local-state/`. Copying only `prophex.db` loses market caches; omitting `encryption.key` makes saved model keys undecryptable, so you will have to enter them again. Chart indicators, layer visibility, UI preferences, and the workspace symbol/timeframe also live in this business database, so back up the whole directory; the browser does not keep a second copy. Pre-migration backups are created only during schema upgrades, not periodically.

**Restore**: stop Prophex, overwrite `.runtime/local-state/` with the backup, then start again.

## Daily operations

| Action | Entry |
|---|---|
| Start | `Start Prophex.cmd` or `pnpm local:start` |
| Stop | `pnpm local:stop` |
| Status | `pnpm local:status` |
| Diagnostics | `pnpm local:doctor` |

Use these entries to stop the app; do not kill the process directly. The gateway needs to finish saving tasks and databases before exit.

## Common states

- **Market data unavailable**: the upstream request timed out or was rate-limited. If cached candles exist locally, the canvas still renders and labels the cache source; if not, the UI explains the reason and offers a retry, and analysis waits for live market data to recover.
- **Proxy required (Clash / VPN)**: the gateway uses only the Windows system proxy or the `HTTPS_PROXY` / `ALL_PROXY` environment variables; there is no in-app proxy setting. There is no required start order: you can start Prophex first and Clash later. Click **Retry connection** in the UI to re-read the system proxy and rebuild all upstream connections for market data, models, chat, and search. A rate-limit message means the same proxy node is still cooling down; switch nodes and reconnect to clear the wait.
- **Model not configured / test failed**: check the API key, endpoint, and network; keys stay on the local machine.
- **UI will not open**: run `pnpm local:status` first to confirm the gateway is running, then check `.runtime/local-state/gateway-stdout.log`.
- **Port in use**: the default is 18432 (UI and API on the same origin); `pnpm dev` uses 5174 separately. Close the program using the port and retry.

## Build from source

```powershell
pnpm install
pnpm runtime:fetch          # optional: pre-download the runtime bundle
pnpm --filter web build     # full frontend build, including type checking
pnpm local:start            # build on demand and start the full app
pnpm check                  # full quality gate (15 stages)
```

Repository layout:

```text
apps/web        React 19 + TypeScript + Vite + KLineCharts
apps/gateway    FastAPI + SQLite + Binance/DeepSeek clients
scripts         contracts / gates / runtime / licenses
vendor          runtime drop point (only README is tracked; content is fetched by runtime:fetch)
notices         full third-party license texts
```

## Privacy and boundaries

- Market-data requests go to Binance; analysis and chat requests go to the model service you configure. In a web-enabled chat, search queries and target URLs are sent to that model service; nothing else is sent externally, and there is no telemetry.
- API keys are stored only in the local state directory, never in logs or frontend artifacts.
- The app does not place orders or connect to trading accounts; all trading decisions and execution are yours.

## Project status

`0.2.0` Beta. Interfaces and database schemas may still change before 1.0; back up `.runtime/local-state/` before upgrading.

## Contributing

[Issues](https://github.com/chaowee/Prophex/issues) and pull requests are welcome; for usage questions and open-ended discussion, use [GitHub Discussions](https://github.com/chaowee/Prophex/discussions). Read [`CONTRIBUTING.md`](CONTRIBUTING.md) first, then confirm:

1. Use Windows x64, Node.js 20+, and pnpm 10, and run `pnpm install`;
2. run the tests for the area you changed, and run the full `pnpm check` for changes that cross the frontend/gateway contract or module boundaries;
3. follow the module boundaries, code hygiene, and documentation rules in [`AGENTS.md`](AGENTS.md);
4. never commit `.runtime/`, keys, personal data, or large files unrelated to this repository.

By participating, you agree to follow [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).

If you use AI assistance, disclose it in the PR description and make sure you understand and have reviewed the generated code.

## Security

Report security problems privately through the repository's **Security → Advisories → Report a vulnerability** flow, not in a public issue. Include the affected version, reproduction steps, and actual impact, and remove keys and personal data first. See [`SECURITY.md`](SECURITY.md) for scope and reporting requirements; only the latest version is supported.

## Sponsor

If Prophex helps you, you can find the sponsor entry under **Settings → About** in the app. Sponsorship does not affect any feature, and the Apache-2.0 license stays the same.

## Disclaimer

Prophex is a research and analysis tool. It is not investment advice and promises no returns. It does not connect to trading accounts or place orders. Trading involves substantial risk; all decisions and execution are your own responsibility. The software is provided "as is" under Apache-2.0, without warranties of any kind.

## License

Apache-2.0. Third-party licenses and notices are in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) and [`notices/`](notices/).
