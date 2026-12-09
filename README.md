<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/readme/logo-for-dark.png">
    <img src=".github/assets/readme/logo-for-light.png" alt="Prophex" width="360">
  </picture>
</h1>

<p align="center">简体中文 | <a href="README.en.md">English</a></p>

<p align="center">
  <a href="https://github.com/chaowee/Prophex/actions/workflows/quality-gates.yml"><img src="https://github.com/chaowee/Prophex/actions/workflows/quality-gates.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="https://github.com/chaowee/Prophex/releases"><img src="https://img.shields.io/github/v/release/chaowee/Prophex" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="License"></a>
  <img src="https://img.shields.io/badge/platform-Windows%20x64-lightgrey" alt="Platform">
  <img src="https://img.shields.io/badge/edition-Portable-18181b" alt="Portable">
  <img src="https://img.shields.io/badge/status-beta-orange" alt="Status">
</p>

<p><strong>以画布为输入、本地优先的主观交易分析工作站。</strong><br>
把看盘、画图、确定性结构识别、AI 分析与可追溯报告放在同一台机器上；<br>
不连接交易账户，也不自动下单。</p>

<p><strong>快速开始</strong>：从 <a href="https://github.com/chaowee/Prophex/releases">GitHub Releases</a> 下载 <code>Prophex-*-windows-x64-portable.zip</code> → 解压到任意可写目录 → 双击 <code>Prophex.exe</code>。Windows 10/11 x64 · 免安装便携版</p>

[为什么是 Prophex](#为什么是-prophex) · [核心能力](#核心能力与工作链路) · [画布输入](#画布即分析输入) · [安装](#安装与使用) · [架构](#架构) · [运维排障](#运维与排障) · [隐私与边界](#隐私与边界)

![三栏工作台](.github/assets/readme/zh/workspace.jpg)

<p align="center"><em>三栏工作台：自选、图表、研究坞；右侧页签按「识别 → 分析 → 报告 → 会话」推进。</em></p>

https://github.com/user-attachments/assets/69f4481e-24e1-48eb-b328-8adbd4e37691

<p align="center"><em>24 秒无声演示：识别 → 分析 → 报告 → 会话。</em></p>

## 这是什么 / 不是什么

Prophex 面向自己做决策的主观交易者：

- 看盘与画图共用一块画布，手绘内容会作为结构化输入进入分析；
- 指标、结构、形态与背离由本地代码按明确规则计算；
- 多角色分析把事实、论据、反面证据与失效路径写成可追溯报告；
- 行情、报告、任务、设置与密钥都留在本机。

它不是：

- 自动交易机器人或交易所账户连接器；
- 策略历史回测（backtesting）、参数寻优或量化因子挖掘平台；
- 投资建议、收益承诺或信号订阅；
- 云端多用户平台。

### 适用范围

| 项目 | 当前范围 |
|---|---|
| 操作系统 | Windows 10/11 x64 |
| 行情 | Binance USDⓈ-M 永续为主，分析期同窗口公开现货 K 线对照 |
| 周期 | 15m / 30m / 1h / 2h / 4h / 6h / 8h / 12h / 1d / 3d / 1w |
| 画布 | 35 项技术指标、20 种手绘资产（含斐波那契、艾略特、谐波与锚定 VWAP） |
| 分析模型 | 用户自备 API Key，可选内置支持的 DeepSeek 模型；接口地址可改为兼容代理 |
| 执行 | 仅做研究与本机提醒，无账户接入 |
| 用户 | 单机单用户；无账户体系、无云端同步 |
| 存储 | SQLite 业务库 + 按交易对分文件的行情库，位于程序同级 `data/`（开发模式为 `.runtime/local-state/`） |
| 许可 | Apache-2.0，见 [`LICENSE`](LICENSE) |

## 为什么是 Prophex

下面按**常见产品形态**对比，不针对任何具体产品；Prophex 不评价其他工具的适用性。

| 维度 | 云端交易机器人 | 通用 AI 聊天 | 传统图表终端 | **Prophex** |
|---|---|---|---|---|
| 数据与密钥 | 上传云端或交易所 | 对话内容上传云端 | 本地或云端 | **全部留在本机** |
| 交易执行 | 自动下单 | 不执行 | 手动下单 | **仅研究，不接账户** |
| 图表如何进入分析 | 指标与策略参数 | 截图或文字描述 | 人工读图 | **手绘资产作为结构化输入** |
| 分析方式 | 固定策略 / 回测 | 通用对话 | 指标与画图 | **确定性结构 + 多角色 AI** |
| 可核查性 | 因产品而异 | 模型与提示词不可见 | 指标可见、产品闭源 | **规则、提示词、门禁全开源** |
| 输出 | 订单 / 收益曲线 | 聊天结论 | 图形与标注 | **可追溯报告 + 价位尺 + 事后核验** |
| 运行方式 | 服务器 / 云 | 浏览器 | 桌面 / 网页 | **Windows 本机单用户** |

Prophex 的差异不在“功能更多”，而在**数据位置、输入形态与可追溯性**：你画的每一笔都是结构化事实，模型与规则看到的是同一份快照，报告能回溯到具体资产和读数。实现上，事实、解释与决定分开——指标和价位由本地代码计算，模型只在既有事实内做正反论证，方案锚点必须来自系统价位；证据不足时宁可降级为观察，审计不通过则标为部分完成。

## 核心能力与工作链路

识别 → 分析 → 报告 → 会话：同一条本地链路，不需要把数据搬去另一个服务。

- **左栏自选**：自选列表（带本机触价提醒状态指示点）、交易对搜索、添加/移除自选；拖动自选行可调整顺序（也可聚焦后按 Alt+↑/↓）。
- **中栏画布与提醒**：K 线图、周期切换、35 项技术指标、20 种手绘资产（含锚定 VWAP）、报告方案点位预览与本机触价提醒。提醒支持盘中触价与收盘确认、Windows 原生桌面通知（点击直达对应标的与提醒列表）、双音提示音与托盘红点徽标；关闭窗口默认隐藏到系统托盘持续守护已设防提醒，停机期间越界会在重启后明确标注。
- **右栏研究坞**（首屏默认停在分析页）：
  - **识别**：基于本地已收盘 K 线确定性扫描趋势线与通道、水平支阻与互换、POC、70% 价值区与高量带、AVWAP 回测、箱体、斐波那契、经典形态、8 族谐波、挤压、背离与关键位信号。默认不污染画布：悬停或点选可虚线预览，支持整组常驻、一键全周期上图与带入会话。
  - **分析**：选择周期、指标方案（四套流派预设或自定义方案，可从当前图表导入，也支持 0 指标裸 K）、参考报告与仓位输入；结合确定性结构、筹码分布、期现订单流与画布快照运行分析，完成后自动切到「报告」。
  - **报告**：点选卡片可在 K 线图上预览方案点位；点「打开」进入完整报告页，查看双栏终审结论、执行方案（入场/失效/目标，含结构扣分与一键触价提醒）、四章分析备忘录、价位尺、事后路径核验、筹码与盘面读数，以及可折叠的质量告警与报告溯源。支持导出独立 HTML 或 Markdown。
  - **会话**：围绕当前报告、识别结构与画布追问；可选联网搜索与抓取。

<table>
  <tr>
    <td width="33%" align="center"><a href=".github/assets/readme/zh/workflow-analysis.jpg"><img src=".github/assets/readme/zh/workflow-analysis.jpg" alt="分析" width="100%"></a><br><sub>分析：指标方案、仓位输入与启动状态</sub></td>
    <td width="33%" align="center"><a href=".github/assets/readme/zh/report.jpg"><img src=".github/assets/readme/zh/report.jpg" alt="报告" width="100%"></a><br><sub>报告：方案投影、历史报告与一键预览</sub></td>
    <td width="33%" align="center"><a href=".github/assets/readme/zh/workflow-chat.jpg"><img src=".github/assets/readme/zh/workflow-chat.jpg" alt="会话" width="100%"></a><br><sub>会话：引用报告与结构继续追问</sub></td>
  </tr>
</table>

<a href=".github/assets/readme/zh/report-body.jpg"><img src=".github/assets/readme/zh/report-body.jpg" alt="报告正文" width="100%"></a>

<p align="center"><em>报告正文：终审结论、执行方案、四章分析备忘录与数据溯源；可导出 HTML 或 Markdown。</em></p>

## 画布即分析输入

图上的每一笔都是这次分析的事实来源，而不是装饰。

- **20 种手绘资产都可以进入分析**：水平/垂直线、趋势线、射线、平行通道、矩形、斐波那契回撤与扩展、谐波、形态轮廓、江恩与斐波那契扇形、艾略特推动/调整、锚定 VWAP、测量、文本、箭头、标记、风险回报框。
- **送入模型的是结构化快照，不是截图**：每条资产带类型、当前锚点和你写的备注；系统按图上几何算出的斐波那契比例与几何读数单独成块，报告会区分「你画的」与「系统算的」。
- **只有可见资产进入分析**：隐藏图层、其他周期的资产、窗口外资产不送；全局隐藏图层时整块不送。分析阶段共享同一份画布快照。
- **部分资产还会生成候选方案**：风险回报框、矩形、水平线与锚定 VWAP 会参与候选方案、评级与盈亏比测算；其余资产作为分析上下文。
- **可追溯、只读**：报告的数据明细会列出每条手绘资产、系统读数与引用它的角色；分析不会改写你的图层，会话也可以围绕画布追问。

## 安装与使用

### 系统要求

- Windows 10/11 x64（Windows 11 已内置 WebView2；Windows 10 如未安装需安装 Microsoft Edge WebView2 Runtime）
- **免安装、零前置依赖**：便携包已内置完整桌面壳、独立 Python 运行时与前端产物，无需安装 Node.js 或 Python
- 运行需要联网以拉取行情与调用模型；离线时可浏览已缓存行情，分析不可用

### 获取与启动（免安装便携版）

1. 前往 [GitHub Releases](https://github.com/chaowee/Prophex/releases) 下载 `Prophex-<版本>-windows-x64-portable.zip` 与 `SHA256SUMS.txt`（可选校验完整性：`Get-FileHash Prophex-*-windows-x64-portable.zip -Algorithm SHA256`）。
2. 将压缩包解压到**任意可写目录**（例如 `D:\Tools\Prophex\`；不要放进 `C:\Program Files\` 等受系统保护的目录，也不要直接在压缩包预览里双击运行）。
3. 双击 `Prophex.exe` 启动独立无边框桌面窗口。

目录结构：

```text
Prophex/
  Prophex.exe                   桌面主程序（双击启动）
  app/                          内置独立 Python 运行时与前端产物（升级时整体替换）
  data/                         首次启动自动生成，存放全部本机数据、密钥、日志与浏览器缓存
  LICENSE / THIRD_PARTY_NOTICES.md / notices/
```

说明：

- **Windows SmartScreen 提示**：便携版未做商业代码签名，首次双击若弹出「Windows 已保护你的电脑」，可先比对 `SHA256SUMS.txt`，确认无误后点击「更多信息 → 仍要运行」。
- **关闭窗口默认最小化到托盘**：点击右上角 `×` 会隐藏窗口而非退出进程，保持本机行情流在线以持续监控已设防的触价提醒；需要彻底关闭时，在系统托盘图标上右键选择「退出 Prophex」。
- **便携边界**：所有业务库、行情库、密钥与 WebView2 用户数据均写入同级 `data/`；唯一系统写入是在当前用户注册表（`HKCU\Software\Classes\AppUserModelId\Prophex.Desktop`）登记通知标识，供 Windows 原生触价提醒使用，不需要管理员权限，移除程序时可删除该项且不影响系统。

### 首次配置

打开界面左侧栏的「设置」：

1. **模型**：填入 API Key，在内置支持的 DeepSeek 模型中选择分析与会话模型；如需经兼容代理访问可修改接口地址，最后点「测试连接」。
2. **输出语言**：中文或英文，决定界面与报告文字。新报告的确定性文字（信号依据、质量项、画布读数）随该设置生成；已保存的旧报告保持生成时的语言，不翻译、不改写。
3. **行情**：默认使用 Binance 公开接口（USDⓈ-M 永续主行情及分析期同窗口公开现货 K 线对照），不需要 API Key。
4. **数据**：可检查行情覆盖、按交易对下载历史 K 线并同步预热近 20 天衍生品基线。

密钥只保存在本机状态目录，由本机访问令牌保护；界面不回显明文。

## 架构

```mermaid
flowchart LR
  SHELL["桌面壳 Prophex.exe<br/>Tauri v2 / WebView2 + 系统托盘与原生提醒"] <-->|HTTP / WebSocket<br/>本机令牌| GW["本地网关<br/>FastAPI"]
  GW <--> DB[("业务库<br/>SQLite")]
  GW <--> MD[("行情库<br/>按交易对分文件")]
  GW <-->|REST / WebSocket| BN["Binance<br/>公开行情"]
  GW <-->|HTTPS| LLM["你配置的模型服务<br/>DeepSeek 或兼容代理"]
```

本地优先的边界：界面只经本机网关读写；业务库、行情库、令牌与加密密钥都在程序同级 `data/`（源码开发模式在 `.runtime/local-state/`）；网关不把业务数据写入云端，也没有遥测。

## 运维与排障

### 日常操作与系统托盘

| 操作 | 入口 |
|---|---|
| 启动 / 唤起窗口 | 双击 `Prophex.exe`（重复启动会自动置顶已有窗口）或点击托盘图标 |
| 后台守护提醒 | 点击右上角 `×` 隐藏到系统托盘，触价提醒与提示音持续生效 |
| 托盘快捷菜单 | 右键托盘图标查看设防/未读计数、直达最新触发、一键全标已读或切换静音 |
| 打开数据目录 | 托盘菜单 →「打开数据目录」（或界面「设置 → 数据」复制路径） |
| 彻底退出 | 托盘菜单 →「退出 Prophex」 |

请从托盘菜单「退出 Prophex」关闭应用，不要在任务管理器强杀进程；网关需要在退出前完成任务与 SQLite WAL 收尾。

### 数据、备份与升级

默认数据目录：`Prophex.exe` 同级 `data/`（源码开发模式为 `.runtime/local-state/`）

| 内容 | 位置 |
|---|---|
| 业务库（设置、报告、任务、画布、触价提醒、自选、界面偏好） | `prophex.db` |
| 行情库（每个交易对一个文件，含 K 线、覆盖台账/上游空段事实、衍生品历史/快照） | `market-data/<SYMBOL>.db` |
| 聊天附件 | `chat-attachments/` |
| WebView2 本地缓存 | `webview/` |
| 本机访问令牌 | `.token` |
| 设置加密密钥 | `encryption.key` |
| 网关结构化日志 | `gateway.log`、`gateway-stdout.log` |
| 迁移前自动备份 | `prophex.db.bak-v1` … `prophex.db.bak-v3` |

**备份**：先从托盘「退出 Prophex」，再复制整个 `data/` 目录（`webview/` 为浏览器缓存可略过）。只复制 `prophex.db` 会丢失行情缓存；不复制 `encryption.key` 会导致已保存的模型密钥无法解密，需要重新填写。图表指标、图层显隐、界面偏好与工作台交易对/周期也在这份业务库里，随整个目录一起备份。迁移前备份只在数据库结构升级时生成，不是周期备份。

**升级**：先彻底退出旧版，将旧目录里的 `data/` 完整复制到新版本解压目录同级（或保留原 `data/`，用新版替换 `Prophex.exe`、`app/` 及许可文件），再双击新版 `Prophex.exe`。

**恢复**：彻底退出 Prophex，用备份覆盖 `data/`，再重新启动。

### 常见状态

- **行情不可用**：上游请求超时或被限流。本机已有缓存 K 线时画布照常渲染并标注缓存来源；尚无缓存时界面说明原因并提供重试，分析会等待实时行情恢复。
- **需要代理（Clash / VPN）**：网关只使用 Windows 系统代理或 `HTTPS_PROXY` / `ALL_PROXY` 环境变量，不做应用内代理设置。启动顺序没有要求：先开应用、后开 Clash 也可以，点界面上的「重试连接」会重新读取系统代理并重建行情、模型、会话与搜索的全部上游连接。若提示限流，说明同一代理节点仍在冷却中；切换代理节点后重新连接才会清除等待。
- **模型未配置 / 测试失败**：检查 API Key、接口地址与网络，并确认所用接口支持内置 DeepSeek 模型清单；密钥只存在本机。
- **启动失败或界面打不开**：确认已完整解压到可写目录（非 `Program Files`、非压缩包内临时目录），查看 `data/gateway-stdout.log` 与 `data/gateway.log` 排查原因；若使用 Windows 10，请确认系统已安装 Microsoft Edge WebView2 Runtime。
- **端口被占用**：便携版会自动从 18432 起探测可用回环端口（18432–18447）；源码开发模式网关默认 18432、`pnpm dev` 使用 5174。

## 隐私与边界

- 行情请求发往 Binance；分析与会话请求发往你配置的模型服务。开启联网的会话时，搜索词与抓取目标 URL 会发送给该模型服务；除此之外不向外部发送数据，也没有遥测。
- API Key 仅存于本机数据目录，不进入日志、不进入前端产物。
- 应用不代替你下单，也不连接交易账户；所有交易决定与执行由你完成。

## 开发与参与贡献

### 开发命令与仓库结构

源码开发需要 Windows x64、Node.js 20+、pnpm 10（`corepack enable`）；无需本机安装 Python，首次运行网关命令会自动下载并校验受管运行时（约 48 MB）。

```powershell
pnpm install                # 首次安装前端依赖
pnpm runtime:fetch          # 可选：预先下载受管 Python 运行时 bundle
pnpm gateway:dev            # 终端 1：启动本地网关 API（18432）
pnpm dev                    # 终端 2：启动前端开发服务器（5174，HMR 并代理到 18432）
pnpm desktop:smoke          # 本地隔离验证便携版运行时与前端产物启动
pnpm check                  # 完整质量门禁（15 段）
```

便携版打包由 GitHub Actions `.github/workflows/release-portable.yml` 在 `windows-latest` 上编译 Tauri 桌面壳并输出到 `release/Prophex-*-windows-x64-portable.zip` 与 `release/SHA256SUMS.txt`（推送 `v*` 标签生成 Draft Release，也可在 Actions 页面手动触发预览构建）。

仓库结构：

```text
apps/desktop    Tauri v2 桌面壳（启动过渡动画、无边框窗口、单实例、系统托盘、原生触价提醒）
apps/web        React 19 + TypeScript + Vite + KLineCharts
apps/gateway    FastAPI + SQLite + Binance/DeepSeek 客户端
scripts         contracts（前后端契约）/ gates（门禁）/ runtime（受管运行时与便携打包）/ licenses（许可扫描）
vendor          运行时落点（仅 README 入库；内容由 runtime:fetch 下载）
notices         第三方许可全文
```

### 参与贡献

欢迎 [Issue](https://github.com/chaowee/Prophex/issues) 与 PR；使用问题与开放式讨论请走 [GitHub Discussions](https://github.com/chaowee/Prophex/discussions)。提交前请阅读 [`CONTRIBUTING.md`](CONTRIBUTING.md)，并确认：

1. Windows x64、Node.js 20+、pnpm 10，并已执行 `pnpm install`；
2. 相关模块测试通过；涉及前后端契约或模块边界的改动，跑完整的 `pnpm check`；
3. 遵循 [`AGENTS.md`](AGENTS.md) 的模块边界、代码洁癖与文档规则；
4. 不提交 `.runtime/`、密钥、个人数据或与本仓库无关的大文件。

参与本项目即表示同意遵守 [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)。

使用 AI 辅助编写代码时，请在 PR 描述中披露，并确保你理解、复核过生成的代码。

## 项目状态

当前为 `0.3.0` Beta。1.0 之前接口与数据库结构仍可能变化，升级前请备份 `data/`（源码开发模式为 `.runtime/local-state/`）。

## 安全

请通过 GitHub 仓库的 **Security → Advisories → Report a vulnerability** 私下报告安全问题，不要开公开 Issue。报告时请附影响版本、复现步骤、实际影响，并先移除密钥与个人数据。范围与要求见 [`SECURITY.md`](SECURITY.md)；当前只支持最新版本。

## 赞助

如果 Prophex 对你有帮助，可以在应用内「设置 → 关于」找到赞助入口。赞助不影响任何功能，Apache-2.0 许可照旧。

## 风险声明

Prophex 是研究与分析工具，不构成投资建议，也不承诺任何收益。交易有风险，所有决定与执行由你自行负责。软件按 Apache-2.0 许可“按现状”提供，不附带任何明示或暗示的担保。

## 许可

Apache-2.0。第三方组件的许可与说明见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) 与 [`notices/`](notices/)。
