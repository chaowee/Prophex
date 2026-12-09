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
  <img src="https://img.shields.io/badge/edition-Portable-18181b" alt="Portable">
  <img src="https://img.shields.io/badge/status-beta-orange" alt="Status">
</p>

<p><strong>A chart-native, local-first discretionary trading analysis workstation.</strong><br>
Charting, drawing, deterministic structure recognition, AI analysis, and traceable reports live on one machine;<br>
it never connects to a trading account or places orders.</p>

<p><strong>Quick start</strong>: download <code>Prophex-*-windows-x64-portable.zip</code> from <a href="https://github.com/chaowee/Prophex/releases">GitHub Releases</a> → extract to any writable folder → double-click <code>Prophex.exe</code>. Windows 10/11 x64 · zero-install portable edition</p>

[Why Prophex](#why-prophex) · [Capabilities](#capabilities-and-workflow) · [Canvas Input](#the-canvas-is-the-analysis-input) · [Install](#install-and-setup) · [Architecture](#architecture) · [Operations](#operations-and-troubleshooting) · [Privacy](#privacy-and-boundaries)

![Three-column workspace](.github/assets/readme/en/workspace.jpg)

<p align="center"><em>Three-column workspace: watchlist, chart, and research dock; the right-hand tabs follow Recognition → Analysis → Report → Chat.</em></p>

https://github.com/user-attachments/assets/760c78b7-f2b1-4eec-b626-1de7df9f44a5

<p align="center"><em>24-second silent demo: Recognition → Analysis → Report → Chat.</em></p>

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

### At a glance

| Item | Current scope |
|---|---|
| OS | Windows 10/11 x64 |
| Market data | Binance USDⓈ-M perpetuals as the primary market; public spot candles for the same analysis window as a cross-check |
| Timeframes | 15m / 30m / 1h / 2h / 4h / 6h / 8h / 12h / 1d / 3d / 1w |
| Canvas | 35 technical indicators and 20 hand-drawn asset kinds (including Fibonacci, Elliott, harmonics, and anchored VWAP) |
| Model | Your own API key; choose from built-in supported DeepSeek models, with an editable endpoint for compatible proxies |
| Execution | Research and local alerts only, with no exchange account integration |
| Users | Single local user; no accounts or cloud sync |
| Storage | SQLite business database plus per-symbol market databases in the sibling `data/` folder (`.runtime/local-state/` in source dev mode) |
| License | Apache-2.0, see [`LICENSE`](LICENSE) |

## Why Prophex

This compares **common product shapes**, not specific products; Prophex makes no claim about any particular tool's fit.

| Dimension | Cloud trading bot | General AI chat | Traditional charting terminal | **Prophex** |
|---|---|---|---|---|
| Data and keys | Uploaded to the cloud or exchange | Conversation content uploaded | Local or cloud | **Stay on your machine** |
| Execution | Places orders automatically | None | Manual orders | **Research only, no account access** |
| How charts enter analysis | Indicators and strategy parameters | Screenshots or text | Human reads the chart | **Drawings become structured input** |
| Analysis | Fixed strategy / backtest | General conversation | Indicators and drawing | **Deterministic structure + multi-role AI** |
| Inspectability | Varies by product | Model and prompts are not visible | Indicators visible, product closed | **Rules, prompts, and gates are open source** |
| Output | Orders / equity curve | Chat conclusions | Charts and annotations | **Traceable report + price ladder + post-hoc verification** |
| Runtime | Server / cloud | Browser | Desktop / web | **Single local user on Windows** |

The difference is not "more features"; it is **where the data lives, how the chart enters analysis, and whether the result can be traced back**: every mark you draw is a structured fact, the model and the rules see the same snapshot, and the report can be traced to specific assets and readouts. Internally, facts, interpretation, and decision are separated: indicators and price levels are computed locally, the model argues only within those facts, and every plan anchor must come from a system-computed level. When evidence is insufficient, the plan is downgraded to watch; a failed audit marks the report as partial.

## Capabilities and workflow

Recognition → Analysis → Report → Chat: one local chain, with no need to move data to another service.

- **Left rail (watchlist)**: watchlist with local price-alert status dots, symbol search, and add/remove; drag rows to reorder (or focus a row and press Alt+↑/↓).
- **Center (canvas & alerts)**: candlestick chart, timeframe switch, 35 technical indicators, 20 hand-drawn asset kinds (including anchored VWAP), report plan-level preview overlays, and local price alerts. Alerts support intraday touch and close confirmation, native Windows notifications (click to jump straight to the symbol and Alerts popover), dual-tone alert audio, and a tray badge; closing the window hides Prophex to the system tray by default so armed alerts keep watching, and events that crossed during downtime are clearly labeled after restart.
- **Right research dock** (defaults to the Analysis tab):
  - **Recognition**: deterministic scans of closed local candles for trendlines and channels, horizontal support/resistance and role flips, POC, 70% value areas, and high-volume bands, AVWAP retests, range boxes, Fibonacci, classic patterns, 8 harmonic families, squeezes, divergences, and key-level signals. It does not pollute the canvas by default: hover or click for dashed previews, pin a group preview, push all timeframes to the chart in one click, or bring a structure into chat.
  - **Analysis**: choose a timeframe, an indicator plan (four style presets or a custom plan, importable from the current chart, plus a zero-indicator price-action-only option), a reference report, and position inputs; combine deterministic structure, volume profile, spot/perp order flow, and the canvas snapshot. When it finishes, the UI switches to the Report tab.
  - **Report**: click a card to preview its plan levels on the chart; click **Open** for the full report view with a two-panel final verdict, an execution plan (entry / invalidation / targets, with structure deductions and one-click price alerts), a four-chapter analysis memo, a price ladder, post-hoc path verification, volume profile and market readouts, and collapsible quality warnings and provenance. Export a standalone HTML file or plain-text Markdown.
  - **Chat**: ask follow-up questions about the current report, recognized structures, and the canvas; optional web search and fetch.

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

## Install and setup

### Requirements

- Windows 10/11 x64 (Windows 11 includes WebView2; on Windows 10, install Microsoft Edge WebView2 Runtime if absent)
- **Zero-install, no runtime prerequisites**: the portable bundle ships the desktop shell, standalone Python runtime, and prebuilt web assets — no Node.js or Python installation is needed
- Internet access is required to fetch live market data and call the model; offline you can still view cached market data, while analysis is unavailable

### Download and launch (portable edition)

1. Download `Prophex-<version>-windows-x64-portable.zip` and `SHA256SUMS.txt` from [GitHub Releases](https://github.com/chaowee/Prophex/releases) (optional integrity check: `Get-FileHash Prophex-*-windows-x64-portable.zip -Algorithm SHA256`).
2. Extract the archive into **any writable folder** (for example `D:\Tools\Prophex\`; do not place it under protected locations such as `C:\Program Files\` or run it directly from inside a zip preview).
3. Double-click `Prophex.exe` to open the frameless desktop window.

Folder layout:

```text
Prophex/
  Prophex.exe                   Desktop application (double-click to launch)
  app/                          Bundled standalone Python runtime and web assets (replace on upgrade)
  data/                         Created on first launch; holds all local data, keys, logs, and WebView2 cache
  LICENSE / THIRD_PARTY_NOTICES.md / notices/
```

Notes:

- **Windows SmartScreen prompt**: the portable binary is unsigned. If Windows shows "Windows protected your PC" on first launch, verify the archive against `SHA256SUMS.txt`, then click **More info → Run anyway**.
- **Closing hides to system tray by default**: clicking `×` hides the window instead of exiting so the local market stream stays connected and armed price alerts keep watching. To exit completely, right-click the tray icon and choose **Quit Prophex**.
- **Portability boundary**: all databases, keys, logs, and WebView2 user data live inside the sibling `data/` folder. The only system-level write is a single per-user registry key (`HKCU\Software\Classes\AppUserModelId\Prophex.Desktop`) required for native Windows toast notifications; no administrator privileges are required, and deleting that key on removal is safe.

### First configuration

Open Settings in the left sidebar:

1. **Model**: enter your API key and select analysis and chat models from the built-in supported DeepSeek models; edit the endpoint if routing through a compatible proxy, then click **Test connection**.
2. **Output language**: Chinese or English. It controls the UI and report text. New reports generate deterministic text (signal evidence, quality items, canvas readouts) in that language; saved reports keep the language they were generated in and are never translated or rewritten.
3. **Market data**: Binance public endpoints are used by default (USDⓈ-M perpetuals as the primary market, plus public spot candles for the same analysis window as a cross-check); no API key is required.
4. **Data**: inspect coverage, download historical candles per symbol, and sync the recent ~20 days of derivatives baseline.

Keys are stored only in the local state directory and protected by the local access token; the UI never echoes plaintext.

## Architecture

```mermaid
flowchart LR
  SHELL["Desktop Shell Prophex.exe<br/>Tauri v2 / WebView2 + System Tray & Native Alerts"] <-->|HTTP / WebSocket<br/>local token| GW["Local Gateway<br/>FastAPI"]
  GW <--> DB[("Business DB<br/>SQLite")]
  GW <--> MD[("Market DBs<br/>one file per symbol")]
  GW <-->|REST / WebSocket| BN["Binance<br/>public market data"]
  GW <-->|HTTPS| LLM["Configured model service<br/>DeepSeek or compatible proxy"]
```

Local-first boundary: the UI only talks to the local gateway; the business database, market databases, local token, and encryption key live in the sibling `data/` folder (`.runtime/local-state/` in source dev mode); business data is never written to a cloud service, and there is no telemetry.

## Operations and troubleshooting

### Daily operations & system tray

| Action | Entry |
|---|---|
| Launch / focus window | Double-click `Prophex.exe` (re-launching brings the existing window to front) or click the tray icon |
| Keep alerts armed in background | Click `×` to hide to the system tray; price alerts and audio stay active |
| Tray quick menu | Right-click the tray icon to inspect armed/unread counts, jump to the latest trigger, mark all read, or toggle sound mute |
| Open data folder | Tray menu → **Open Data Folder** (or copy the path under **Settings → Data**) |
| Quit completely | Tray menu → **Quit Prophex** |

Use **Quit Prophex** from the tray menu instead of killing the process in Task Manager so the gateway can flush tasks and SQLite WAL cleanly before exit.

### Data, backup, and upgrades

Default data directory: sibling `data/` next to `Prophex.exe` (`.runtime/local-state/` in source dev mode)

| Content | Location |
|---|---|
| Business database (settings, reports, tasks, canvas, price alerts, watchlist, UI preferences) | `prophex.db` |
| Market data (one file per symbol: candles, coverage ledger/upstream-empty facts, derivatives history/snapshots) | `market-data/<SYMBOL>.db` |
| Chat attachments | `chat-attachments/` |
| WebView2 local cache | `webview/` |
| Local access token | `.token` |
| Settings encryption key | `encryption.key` |
| Gateway structured logs | `gateway.log`, `gateway-stdout.log` |
| Pre-migration backups | `prophex.db.bak-v1` … `prophex.db.bak-v3` |

**Backup**: quit Prophex from the tray menu first, then copy the entire `data/` folder (`webview/` is browser cache and can be skipped). Copying only `prophex.db` loses market caches; omitting `encryption.key` makes saved model keys undecryptable, so you will have to enter them again. Chart indicators, layer visibility, UI preferences, and the workspace symbol/timeframe also live in this business database, so back up the whole directory. Pre-migration backups are created only during schema upgrades, not periodically.

**Upgrade**: quit the existing version completely, copy its `data/` folder beside the newly extracted `Prophex.exe` (or keep `data/` in place and replace `Prophex.exe`, `app/`, and the license files), then launch the new version.

**Restore**: quit Prophex completely, overwrite `data/` with the backup, then launch again.

### Common states

- **Market data unavailable**: the upstream request timed out or was rate-limited. If cached candles exist locally, the canvas still renders and labels the cache source; if not, the UI explains the reason and offers a retry, and analysis waits for live market data to recover.
- **Proxy required (Clash / VPN)**: the gateway uses only the Windows system proxy or the `HTTPS_PROXY` / `ALL_PROXY` environment variables; there is no in-app proxy setting. There is no required start order: you can start Prophex first and Clash later. Click **Retry connection** in the UI to re-read the system proxy and rebuild all upstream connections for market data, models, chat, and search. A rate-limit message means the same proxy node is still cooling down; switch nodes and reconnect to clear the wait.
- **Model not configured / test failed**: check the API key, endpoint, and network, and confirm the endpoint serves the built-in supported DeepSeek models; keys stay on the local machine.
- **Startup fails or UI will not open**: verify the archive was extracted to a writable folder (not `Program Files` or a zip preview), inspect `data/gateway-stdout.log` and `data/gateway.log`, and on Windows 10 ensure Microsoft Edge WebView2 Runtime is installed.
- **Port in use**: the portable edition automatically selects an available loopback port starting at 18432 (18432–18447); in source dev mode, the gateway defaults to 18432 and `pnpm dev` uses 5174.

## Privacy and boundaries

- Market-data requests go to Binance; analysis and chat requests go to the model service you configure. In a web-enabled chat, search queries and target URLs are sent to that model service; nothing else is sent externally, and there is no telemetry.
- API keys are stored only in the local data directory, never in logs or frontend artifacts.
- The app does not place orders or connect to trading accounts; all trading decisions and execution are yours.

## Development and contributing

### Development commands and repository layout

Source development requires Windows x64, Node.js 20+, and pnpm 10 (`corepack enable`). No local Python installation is needed: the first gateway command downloads and verifies the managed runtime bundle (~48 MB).

```powershell
pnpm install                # one-time frontend dependency setup
pnpm runtime:fetch          # optional: pre-download the managed Python runtime bundle
pnpm gateway:dev            # terminal 1: start the local Gateway API (18432)
pnpm dev                    # terminal 2: start the frontend dev server (5174, HMR + proxy to 18432)
pnpm desktop:smoke          # isolated verification of the portable Python runtime + built web UI
pnpm check                  # full quality gate (15 stages)
```

Portable releases are built on GitHub Actions (`windows-latest`) by `.github/workflows/release-portable.yml`, which compiles the Tauri desktop shell and outputs `release/Prophex-*-windows-x64-portable.zip` + `release/SHA256SUMS.txt` (uploaded to a Draft Release on `v*` tags, or as an artifact on manual `workflow_dispatch` preview builds).

Repository layout:

```text
apps/desktop    Tauri v2 desktop shell (startup animation, frameless window, single instance, tray, native alerts)
apps/web        React 19 + TypeScript + Vite + KLineCharts
apps/gateway    FastAPI + SQLite + Binance/DeepSeek clients
scripts         contracts / gates / runtime (managed runtime & portable bundler) / licenses
vendor          runtime drop point (only README is tracked; content is fetched by runtime:fetch)
notices         full third-party license texts
```

### Contributing

[Issues](https://github.com/chaowee/Prophex/issues) and pull requests are welcome in English or Chinese; for usage questions and open-ended discussion, use [GitHub Discussions](https://github.com/chaowee/Prophex/discussions). Read [`CONTRIBUTING.md`](CONTRIBUTING.md) (in Chinese) first, then confirm:

1. Use Windows x64, Node.js 20+, and pnpm 10, and run `pnpm install`;
2. run the tests for the area you changed, and run the full `pnpm check` for changes that cross the frontend/gateway contract or module boundaries;
3. follow the module boundaries, code hygiene, and documentation rules in [`AGENTS.md`](AGENTS.md) (in Chinese);
4. never commit `.runtime/`, keys, personal data, or large files unrelated to this repository.

By participating, you agree to follow [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) (in Chinese).

If you use AI assistance, disclose it in the PR description and make sure you understand and have reviewed the generated code.

## Project status

`0.3.0` Beta. Interfaces and database schemas may still change before 1.0; back up `data/` (`.runtime/local-state/` in source dev mode) before upgrading.

## Security

Report security problems privately through the repository's **Security → Advisories → Report a vulnerability** flow, not in a public issue. Include the affected version, reproduction steps, and actual impact, and remove keys and personal data first. See [`SECURITY.md`](SECURITY.md) (in Chinese) for scope and reporting requirements; only the latest version is supported.

## Sponsor

If Prophex helps you, you can find the sponsor entry under **Settings → About** in the app. Sponsorship does not affect any feature, and the Apache-2.0 license stays the same.

## Disclaimer

Prophex is a research and analysis tool. It is not investment advice and promises no returns. Trading involves substantial risk; all decisions and execution are your own responsibility. The software is provided "as is" under Apache-2.0, without warranties of any kind.

## License

Apache-2.0. Third-party licenses and notices are in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) and [`notices/`](notices/).
