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
  <img src="https://img.shields.io/badge/node-%3E%3D20-339933" alt="Node">
  <img src="https://img.shields.io/badge/status-beta-orange" alt="Status">
</p>

<p><strong>以画布为输入、本地优先的主观交易分析工作站。</strong><br>
把看盘、画图、确定性结构识别、AI 分析与可追溯报告放在同一台机器上；<br>
不连接交易账户，也不自动下单。</p>

<p><strong>快速开始</strong>：<code>pnpm install</code> → <code>pnpm local:start</code> → 打开 <a href="http://127.0.0.1:18432">http://127.0.0.1:18432</a>。Windows x64 · Node.js 20+</p>

[为什么是 Prophex](#为什么是-prophex) · [功能](#功能) · [界面](#界面) · [工作链路](#工作链路) · [架构](#架构) · [安装](#安装与启动) · [隐私](#隐私与边界)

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

## 适用范围

| 项目 | 当前范围 |
|---|---|
| 操作系统 | Windows 10/11 x64 |
| 行情 | Binance USDⓈ-M 永续为主，分析期同窗口公开现货 K 线对照 |
| 周期 | 15m / 30m / 1h / 2h / 4h / 6h / 8h / 12h / 1d / 3d / 1w |
| 画布 | 35 项技术指标、20 种手绘资产（含斐波那契、艾略特、谐波与锚定 VWAP） |
| 分析模型 | 用户自备模型 API Key，默认 DeepSeek 兼容接口；模型名与接口地址可改 |
| 执行 | 不连接交易账户、不自动下单；只做研究与提醒 |
| 用户 | 单机单用户；无账户体系、无云端同步 |
| 存储 | SQLite 业务库 + 按交易对分文件的行情库，位于 `.runtime/local-state/` |
| 许可 | Apache-2.0，见 [`LICENSE`](LICENSE) |

## 功能

- **画布**：K 线、35 项技术指标与 20 种手绘资产（含锚定 VWAP）；手绘内容会作为结构化输入进入分析。
- **识别**：基于本地已收盘 K 线确定性扫描趋势与通道、水平支阻与互换、POC、70% 价值区与高量带、AVWAP 回测、箱体、斐波那契、经典形态、8 族谐波、挤压、背离与关键位信号。
- **分析**：四套流派预设或自定义指标方案，结合确定性结构、筹码分布、期现订单流与画布快照。
- **报告**：双栏终审结论、执行方案、四章分析备忘录、价位尺、事后路径核验、质量告警与报告溯源；支持 HTML / Markdown 导出。
- **会话**：围绕当前报告、识别结构与画布追问；可选联网搜索与抓取。
- **提醒**：盘中触价与收盘确认，Web Audio 提示音与浏览器通知；停机期间越界会明确标注。

## 为什么是 Prophex

下面按**常见产品形态**对比，不针对任何具体产品；Prophex 不评价其他工具的适用性。

| 维度 | 云端交易机器人 | 通用 AI 聊天 | 传统图表终端 | **Prophex** |
|---|---|---|---|---|
| 数据与密钥 | 上传云端或交易所 | 对话内容上传云端 | 本地或云端 | **全部留在本机** |
| 交易执行 | 自动下单 | 不执行 | 手动下单 | **不连接账户、不下单** |
| 图表如何进入分析 | 指标与策略参数 | 截图或文字描述 | 人工读图 | **手绘资产作为结构化输入** |
| 分析方式 | 固定策略 / 回测 | 通用对话 | 指标与画图 | **确定性结构 + 多角色 AI** |
| 可核查性 | 因产品而异 | 模型与提示词不可见 | 指标可见、产品闭源 | **规则、提示词、门禁全开源** |
| 输出 | 订单 / 收益曲线 | 聊天结论 | 图形与标注 | **可追溯报告 + 价位尺 + 事后核验** |
| 运行方式 | 服务器 / 云 | 浏览器 | 桌面 / 网页 | **Windows 本机单用户** |

Prophex 的差异不在“功能更多”，而在**数据位置、输入形态与可追溯性**：你画的每一笔都是结构化事实，模型与规则看到的是同一份快照，报告能回溯到具体资产和读数。实现上，事实、解释与决定分开——指标和价位由本地代码计算，模型只在既有事实内做正反论证，方案锚点必须来自系统价位；证据不足时宁可降级为观察，审计不通过则标为部分完成。

## 工作链路

识别 → 分析 → 报告 → 会话：同一条本地链路，不需要把数据搬去另一个服务。

![三栏工作台](.github/assets/readme/zh/workspace.jpg)

<p align="center"><em>三栏工作台：自选、图表、研究坞；右侧页签按「识别 → 分析 → 报告 → 会话」推进。</em></p>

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

## 系统要求

- Windows x64
- Node.js 20 或更高版本（源码模式启动时用于按需构建前端；当前仓库未提供预打包安装包）
- pnpm 10（首次安装前端依赖；Node.js 自带 Corepack，可执行 `corepack enable` 启用）
- 首次启动需要联网（拉取行情、调用模型）；离线时可看已缓存行情，分析不可用
- Python 无需安装：首次启动自动下载并校验固定版本的 Windows CPython 运行时与离线 wheelhouse（约 48 MB，仅一次；也可先执行 `pnpm runtime:fetch`）

## 安装与启动

1. 解压或克隆仓库到一个可写目录。
2. 首次运行先安装前端依赖（只需一次）：

   ```powershell
   pnpm install
   ```

   这一步不会被 `Start Prophex.cmd` 自动执行；缺少 `node_modules` 时首次前端构建会失败。

3. 启动：双击 `Start Prophex.cmd`，或在仓库根目录执行：

   ```powershell
   pnpm local:start
   ```

   首次启动会自动下载并校验运行时（约 48 MB，只需一次）；也可以先手动执行 `pnpm runtime:fetch`。

4. 打开 <http://127.0.0.1:18432>。界面与 API 同源，由网关托管；前端自动携带本机令牌访问。

`Start Prophex.cmd` 会检测 Node.js 版本与是否可用、准备受管 Python 环境、按需构建前端并启动网关。前端产物没有变化时不会重新构建。

## 首次配置

打开界面左侧栏的「设置」：

1. **模型**：填入模型 API Key；需要时修改模型名或接口地址，点「测试连接」。默认使用 DeepSeek 兼容接口。
2. **输出语言**：中文或英文，决定界面与报告文字。新报告的确定性文字（信号依据、质量项、画布读数）随该设置生成；已保存的旧报告保持生成时的语言，不翻译、不改写。
3. **行情**：默认使用 Binance 公开接口（USDⓈ-M 永续主行情及分析期同窗口公开现货 K 线对照），不需要 API Key。
4. **数据**：可检查行情覆盖、按交易对下载历史 K 线并同步预热近 20 天衍生品基线。

密钥只保存在本机状态目录，由本机访问令牌保护；界面不回显明文。

## 界面

- **左栏**：自选列表（带本机触价提醒状态指示点）、交易对搜索、添加/移除自选；拖动自选行可调整顺序（也可聚焦后按 Alt+↑/↓）。
- **中栏**：K 线图、周期切换、指标、绘图工具（含锚定 VWAP）、本机触价提醒与报告方案点位预览。提醒支持盘中触价与收盘确认、Web Audio 提示音与浏览器通知；停机期间越界会在重启后明确标注。
- **右栏研究坞**（首屏默认停在分析页）：
  - **识别**：基于本地已收盘 K 线确定性扫描趋势线/通道、水平支阻与互换、POC、70% 价值区与高量带、AVWAP 回测、箱体、斐波那契、经典形态、8 族谐波、挤压、背离与关键位信号。默认不污染画布：悬停或点选可虚线预览，支持整组常驻、一键全周期上图与带入会话。
  - **分析**：选择周期、指标方案（四套流派预设或自定义方案，可从当前图表导入，也支持 0 指标裸 K）、参考报告与仓位输入；结合确定性结构、筹码分布、期现订单流与画布快照运行分析。完成后自动切到「报告」。
  - **报告**：点选卡片可在 K 线图上预览方案点位；点「打开」进入完整报告页，查看双栏终审结论、执行方案（入场/失效/目标，含结构扣分与一键触价提醒）、四章分析备忘录、价位尺、事后路径核验、筹码与盘面读数，以及可折叠的质量告警与报告溯源。支持导出 HTML 或 Markdown。
  - **会话**：围绕当前报告、识别结构与画布提问。

## 架构

```mermaid
flowchart LR
  UI["浏览器界面<br/>React 19 + KLineCharts"] <-->|HTTP / WebSocket<br/>本机令牌| GW["本地网关<br/>FastAPI"]
  GW <--> DB[("业务库<br/>SQLite")]
  GW <--> MD[("行情库<br/>按交易对分文件")]
  GW <-->|REST / WebSocket| BN["Binance<br/>公开行情"]
  GW <-->|HTTPS| LLM["你配置的模型服务<br/>DeepSeek 兼容"]
```

本地优先的边界：浏览器只经网关读写；业务库、行情库、令牌与加密密钥都在 `.runtime/local-state/`；网关不把业务数据写入云端，也没有遥测。

## 数据与备份

默认状态目录：`.runtime/local-state/`

| 内容 | 位置 |
|---|---|
| 业务库（设置、报告、任务、画布、触价提醒、自选、界面偏好） | `prophex.db` |
| 行情库（每个交易对一个文件，含 K 线、覆盖台账/上游空段事实、衍生品历史/快照） | `market-data/<SYMBOL>.db` |
| 聊天附件 | `chat-attachments/` |
| 本机访问令牌 | `.token` |
| 设置加密密钥 | `encryption.key` |
| 网关结构化日志 | `gateway.log`、`gateway-stdout.log` |
| 迁移前自动备份 | `prophex.db.bak-v1` … `prophex.db.bak-v3` |

**备份**：先停止 Prophex，再复制整个 `.runtime/local-state/`。只复制 `prophex.db` 会丢失行情缓存；不复制 `encryption.key` 会导致已保存的模型密钥无法解密，需要重新填写。图表指标、图层显隐、界面偏好与工作台交易对/周期也在这份业务库里，随整个目录一起备份；浏览器只保留这一份。迁移前备份只在数据库结构升级时生成，不是周期备份。

**恢复**：停止 Prophex，用备份覆盖 `.runtime/local-state/`，再启动。

## 日常运维

| 操作 | 入口 |
|---|---|
| 启动 | `Start Prophex.cmd` 或 `pnpm local:start` |
| 停止 | `pnpm local:stop` |
| 状态 | `pnpm local:status` |
| 诊断 | `pnpm local:doctor` |

停止请用上述入口，不要直接结束进程；网关需要在退出前完成任务与数据库的收尾。

## 常见状态

- **行情不可用**：上游请求超时或被限流。本机已有缓存 K 线时画布照常渲染并标注缓存来源；尚无缓存时界面说明原因并提供重试，分析会等待实时行情恢复。
- **需要代理（Clash / VPN）**：网关只使用 Windows 系统代理或 `HTTPS_PROXY` / `ALL_PROXY` 环境变量，不做应用内代理设置。启动顺序没有要求：先开应用、后开 Clash 也可以，点界面上的「重试连接」会重新读取系统代理并重建行情、模型、会话与搜索的全部上游连接。若提示限流，说明同一代理节点仍在冷却中；切换代理节点后重新连接才会清除等待。
- **模型未配置 / 测试失败**：检查 API Key、接口地址与网络；密钥只存在本机。
- **界面打不开**：先运行 `pnpm local:status`，确认网关在运行；再看 `.runtime/local-state/gateway-stdout.log`。
- **端口被占用**：默认使用 18432（界面与 API 同源）；`pnpm dev` 单独使用 5174。关闭占用端口的程序后重试。

## 从源码构建

```powershell
pnpm install
pnpm runtime:fetch          # 可选：预先下载运行时 bundle
pnpm --filter web build     # 完整构建前端（含类型检查）
pnpm local:start            # 按需构建并启动完整应用
pnpm check                  # 完整质量门禁（15 段）
```

仓库结构：

```text
apps/web        React 19 + TypeScript + Vite + KLineCharts
apps/gateway    FastAPI + SQLite + Binance/DeepSeek 客户端
scripts         contracts（前后端契约）/ gates（门禁）/ runtime（本地运行时）/ licenses（许可扫描）
vendor          运行时落点（仅 README 入库；内容由 runtime:fetch 下载）
notices         第三方许可全文
```

## 隐私与边界

- 行情请求发往 Binance；分析与会话请求发往你配置的模型服务。开启联网的会话时，搜索词与抓取目标 URL 会发送给该模型服务；除此之外不向外部发送数据，也没有遥测。
- API Key 仅存于本机状态目录，不进入日志、不进入前端产物。
- 应用不代替你下单，也不连接交易账户；所有交易决定与执行由你完成。

## 项目状态

当前为 `0.2.0` Beta。1.0 之前接口与数据库结构仍可能变化，升级前请备份 `.runtime/local-state/`。

## 参与贡献

欢迎 [Issue](https://github.com/chaowee/Prophex/issues) 与 PR；使用问题与开放式讨论请走 [GitHub Discussions](https://github.com/chaowee/Prophex/discussions)。提交前请阅读 [`CONTRIBUTING.md`](CONTRIBUTING.md)，并确认：

1. Windows x64、Node.js 20+、pnpm 10，并已执行 `pnpm install`；
2. 相关模块测试通过；涉及前后端契约或模块边界的改动，跑完整的 `pnpm check`；
3. 遵循 [`AGENTS.md`](AGENTS.md) 的模块边界、代码洁癖与文档规则；
4. 不提交 `.runtime/`、密钥、个人数据或与本仓库无关的大文件。

参与本项目即表示同意遵守 [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)。

使用 AI 辅助编写代码时，请在 PR 描述中披露，并确保你理解、复核过生成的代码。

## 安全

请通过 GitHub 仓库的 **Security → Advisories → Report a vulnerability** 私下报告安全问题，不要开公开 Issue。报告时请附影响版本、复现步骤、实际影响，并先移除密钥与个人数据。范围与要求见 [`SECURITY.md`](SECURITY.md)；当前只支持最新版本。

## 赞助

如果 Prophex 对你有帮助，可以在应用内「设置 → 关于」找到赞助入口。赞助不影响任何功能，Apache-2.0 许可照旧。

## 风险声明

Prophex 是研究与分析工具，不构成投资建议，也不承诺任何收益。它不连接交易账户、不自动下单。交易有风险，所有决定与执行由你自行负责。软件按 Apache-2.0 许可“按现状”提供，不附带任何明示或暗示的担保。

## 许可

Apache-2.0。第三方组件的许可与说明见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) 与 [`notices/`](notices/)。
