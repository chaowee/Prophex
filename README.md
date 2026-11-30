# Prophex

简体中文 | [English](README.en.md)

![License](https://img.shields.io/badge/license-Apache--2.0-blue)
![Platform](https://img.shields.io/badge/platform-Windows%20x64-lightgrey)
![Node](https://img.shields.io/badge/node-%3E%3D20-339933)
![Status](https://img.shields.io/badge/status-beta-orange)

**本地优先的主观交易分析工作站。** 把看盘、画图、确定性结构识别、AI 分析与可追溯报告放在同一台机器上；不连接交易账户，也不自动下单。

![Prophex](.github/assets/readme/hero.jpg)

> **快速开始**：`pnpm install` → `pnpm local:start` → 打开 <http://127.0.0.1:18432>。Windows x64 · Node.js 20+ · 单用户本地运行。

## 这是什么 / 不是什么

Prophex 面向需要自己作决定的主观交易者：

- 看盘与画图在同一个画布，画布资产会作为结构化输入进入分析，并参与方案生成与盈亏比测算；
- 指标、结构、形态与背离由本地代码按明确规则计算；
- 多角色分析把事实、论据、反证与失效路径展开成可追溯报告；
- 行情、报告、任务、设置与密钥都留在本机。

它不是：

- 自动交易机器人或交易所账户连接器；
- 投资建议、收益承诺或信号订阅服务；
- 云端多用户平台；当前只支持 Windows x64 单用户本地运行。

## 适用范围

| 项目 | 当前范围 |
|---|---|
| 操作系统 | Windows 10/11 x64 |
| 行情 | Binance USDⓈ-M 永续为主，分析期同窗口公开现货 K 线对照 |
| 周期 | 15m / 30m / 1h / 2h / 4h / 6h / 8h / 12h / 1d / 3d / 1w |
| 画布 | 35 项技术指标、20 种手绘资产（含斐波那契、艾略特、谐波与锚定 VWAP） |
| 分析模型 | 用户自备 DeepSeek API Key；可修改模型名与接口地址 |
| 执行 | 不连接交易账户、不自动下单；只做研究与提醒 |
| 用户 | 单机单用户；无账户体系、无云端同步 |
| 存储 | SQLite 业务库 + 按交易对分文件的行情库，位于 `.runtime/local-state/` |
| 许可 | Apache-2.0，见 [`LICENSE`](LICENSE) |

## 功能

- **画布**：K 线、指标与 20 种手绘资产（含锚定 VWAP）；右侧留白可拖至 80%，最后一次位置会记住。可见画布资产会作为结构化上下文进入分析。
- **识别**：趋势线与通道、水平支阻与互换、POC 与高量带、AVWAP 回测、箱体、斐波那契、经典形态、8 族谐波、挤压、背离与关键位 K 线信号。
- **分析**：四套流派预设或自定义指标方案，结合确定性结构、筹码分布、期现订单流与画布快照。
- **报告**：终审结论、语义委托票据、四章因果备忘录、空间价位尺、实盘路径核验、质量告警与溯源；支持 HTML / Markdown 导出。
- **会话**：围绕当前报告、识别结构与画布追问；可选联网搜索与抓取。
- **提醒**：盘中触价与收盘确认，Web Audio 提示音与浏览器通知；停机期间越界会如实标注。
- **本地优先**：业务数据与密钥留在本机；不向外部发送遥测。

## 工作链路

识别 → 分析 → 报告 → 会话：同一条本地链路，不需要把数据搬去另一个服务。

![三栏工作台](.github/assets/readme/workspace.jpg)

*三栏工作台：自选、图表、研究坞；右侧页签按「识别 → 分析 → 报告 → 会话」推进。*

<table>
  <tr>
    <td width="33%"><a href=".github/assets/readme/workflow-analysis.jpg"><img src=".github/assets/readme/workflow-analysis.jpg" alt="分析" width="100%"></a><br><sub>分析：指标方案、仓位输入与 8 步管线</sub></td>
    <td width="33%"><a href=".github/assets/readme/report.jpg"><img src=".github/assets/readme/report.jpg" alt="报告" width="100%"></a><br><sub>报告：终审结论、执行方案与可追溯正文</sub></td>
    <td width="33%"><a href=".github/assets/readme/workflow-chat.jpg"><img src=".github/assets/readme/workflow-chat.jpg" alt="会话" width="100%"></a><br><sub>会话：引用报告与结构继续追问</sub></td>
  </tr>
</table>

## 画布即分析输入

图上的每一笔都不是装饰，而是这次分析的事实来源。

- **20 种手绘资产均可入参**：水平/垂直线、趋势线、射线、平行通道、矩形、斐波那契回撤与扩展、谐波、形态轮廓、江恩与斐波那契扇形、艾略特推动/调整、锚定 VWAP、测量、文本、箭头、标记、风险回报框。
- **送的是结构化快照，不是截图**：每条资产带类型、当前锚点和你写的备注；系统按图上几何另算的斐波那契比例与几何读数单独成块，报告会区分「你画的」与「系统算的」。
- **可见性即边界**：隐藏图层、非当前周期、窗口外资产不送；全局隐藏图层时整块不送。分析角色共享同一份快照（情绪角色除外）。
- **参与确定性候选**：风险回报框、矩形、水平线与锚定 VWAP 会生成画布候选方案，进入评级、结构扣分与盈亏比测算；其余资产作为多角色分析的上下文。
- **可追溯、只读**：报告的数据明细会列出每条画布资产、系统读数，以及引用它的角色；分析不会改写你的图层，会话也可以围绕画布追问。

## 系统要求

- Windows x64
- Node.js 20 或更高版本（源码模式启动时用于按需构建前端；当前仓库未提供预打包安装包）
- pnpm 10（首次安装前端依赖；Node.js 自带 Corepack，可执行 `corepack enable` 启用）
- 首次启动可联网（拉取行情、调用模型）；离线时可看已缓存行情，分析不可用
- Python 无需安装：仓库自带 Windows CPython 运行时与离线 wheelhouse

## 安装与启动

1. 解压或克隆仓库到一个可写目录。
2. 首次运行先安装前端依赖（只需一次）：

   ```powershell
   pnpm install
   ```

   `Start Prophex.cmd` 不会替你执行这一步；没有 `node_modules` 时首次前端构建会失败。

3. 启动：双击 `Start Prophex.cmd`，或在仓库根目录执行：

   ```powershell
   pnpm local:start
   ```

4. 打开 <http://127.0.0.1:18432>。界面与 API 同源，由网关托管；前端自动携带本机令牌访问。

`Start Prophex.cmd` 会检测 Node.js 版本与是否可用、准备受管 Python 环境、按需构建前端并启动网关。前端产物没有变化时不会重新构建。

## 首次配置

打开界面左侧栏的「设置」：

1. **模型**：填入 DeepSeek API Key；需要时修改模型名或接口地址，点「测试连接」。
2. **输出语言**：中文或英文，同时决定界面、报告正文与分析提示词。新报告的确定性文字（信号依据、质量项、画布读数）随该设置生成；已保存的旧报告保持生成时的语言，不翻译、不改写。
3. **行情**：默认使用 Binance 公开接口（USDⓈ-M 永续主行情及分析期同窗口公开现货 K 线对照），不需要 API Key。
4. **数据**：可检查行情覆盖、按交易对下载历史 K 线并同步预热近 20 天衍生品基线。

密钥只保存在本机状态目录，由本地令牌保护；界面不回显明文。

## 界面

- **左栏**：自选列表（带本机触价提醒状态指示点）、交易对搜索、添加/移除自选；拖动自选行可调整顺序（也可聚焦后按 Alt+↑/↓）。
- **中栏**：K 线图、周期切换、指标、绘图工具（含锚定 VWAP）、本机触价提醒（支持盘中触价与收盘确认、Web Audio 合成提示音与浏览器通知授权，停机期间越界在重启后如实标注）、报告方案点位预览叠加；右侧留白可直接向右拖出至 80%，最后一次位置会被记住。
- **右栏研究坞**（首屏默认停在分析页）：
  - **识别**：基于本地已收盘 K 线确定性扫描趋势线与平行通道、水平关键支阻与支阻互换、突出筹码峰（POC）与高量成交带、波段极值锚定 VWAP 回测、横盘箱体、主波段斐波那契回调、经典图表形态（三角形/楔形/旗形、双顶底、头肩顶底、8 族标准谐波含投影反转区）、BOLL/KC 波动率挤压与释放、常规及顺势隐性背离与关键位 K 线信号；默认不污染画布，支持悬停/点选虚线预览、整组常驻预览、一键全周期上图及带入会话追问。
  - **分析**：选择周期、指标方案（四套流派预设或与看盘图表解耦的自定义指标方案，支持从当前图表一键导入及 0 指标纯裸 K 分析）、参考报告与仓位输入，结合主周期确定性形态共振、筹码分布与期现订单流启动一次完整分析；分析完成后自动切至「报告」页签呈现新报告。
  - **报告**：点选卡片即可在 K 线图上预览该份报告的方案点位，点「打开」进入整页买方精算作战单——查看等高双联终审结论与三格语义委托票据（含结构扣分依据与一键设防触价提醒）、四章因果备忘录（内联语义微底色强调签）、纵向空间价位尺、基于本地已收盘 K 线的实盘路径核验、筹码分布与盘面读数，以及折叠收纳的质量告警与制作溯源审计，支持导出独立 HTML 或纯文本 Markdown。
  - **会话**：围绕当前报告、识别结构与画布提问。

图上画的东西属于你：分析只读取当前可见的画布资产，不会自动改写你的图层；进入模型的内容与可见性边界见上文「画布即分析输入」。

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

**备份**：先停止 Prophex，再复制整个 `.runtime/local-state/`。只复制 `prophex.db` 会丢失行情缓存；不复制 `encryption.key` 会导致已保存的模型密钥无法解密，需要重新填写。图表指标、图层显隐、右侧留白、聊天页签与工作台交易对/周期也在这份业务库里，随整个目录一起备份；浏览器不再保存第二份。迁移前备份只在 schema 升级时生成，不是周期备份。

**恢复**：停止 Prophex，用备份覆盖 `.runtime/local-state/`，再启动。

## 日常运维

| 操作 | 入口 |
|---|---|
| 启动 | `Start Prophex.cmd` 或 `pnpm local:start` |
| 停止 | `pnpm local:stop` |
| 状态 | `pnpm local:status` |
| 诊断 | `pnpm local:doctor` |

停止请用上述入口，不要直接结束进程；网关需要在退出前收口任务与数据库。

## 常见状态

- **行情不可用**：上游请求超时或被限流。本机已有缓存 K 线时画布照常渲染并标注缓存来源；尚无缓存时界面说明原因并提供重试，分析会等待实时行情恢复。
- **需要代理（Clash / VPN）**：网关只使用 Windows 系统代理或 `HTTPS_PROXY` / `ALL_PROXY` 环境变量，不做应用内代理设置。启动顺序不再要求：先开应用、后开 Clash 也可以，点界面上的「重试连接」会重新读取系统代理并重建行情、模型、会话与搜索的全部上游连接。若提示限流，说明同一出口仍在冷却中；切换出口后再重连才会清除等待。
- **模型未配置 / 测试失败**：检查 API Key、接口地址与网络；密钥只存在本机。
- **界面打不开**：先运行 `pnpm local:status`，确认网关在运行；再看 `.runtime/local-state/gateway-stdout.log`。
- **端口被占用**：默认使用 18432（界面与 API 同源）；`pnpm dev` 单独使用 5174。关闭占用端口的程序后重试。

## 从源码构建

```powershell
pnpm install
pnpm --filter web build     # 完整构建前端（含类型检查）
pnpm local:start            # 按需构建并启动完整应用
pnpm check                  # 15 段质量门禁
```

仓库结构：

```text
apps/web        React 19 + TypeScript + Vite + KLineCharts
apps/gateway    FastAPI + SQLite + Binance/DeepSeek 客户端
scripts         contracts（跨端契约）/ gates（门禁）/ runtime（本地运行时）/ licenses（许可扫描）
vendor          随附 Python 与离线 wheelhouse
notices         第三方许可全文
```

## 分发内容

随源码分发时保留：

- `apps/`、`scripts/`、`vendor/`
- `package.json`、`pnpm-lock.yaml`、`pnpm-workspace.yaml`
- 产品文档：`README.md`、`README.en.md`、`AGENTS.md`、`apps/gateway/README.md`、`apps/web/README.md`、`apps/gateway/tests/samples/README.md`
- `Start Prophex.cmd`
- `.github/assets/readme/`（README 图片）
- `LICENSE`、`THIRD_PARTY_NOTICES.md`、`notices/`

不要分发：`.runtime/`（本机数据与日志）、`node_modules/`、`备用-不清理/`、构建缓存。

## 隐私与边界

- 行情请求发往 Binance；分析与会话请求发往你配置的模型服务。开启联网的会话，搜索词与抓取目标 URL 会由该模型服务执行；除此之外不向外部发送数据，也没有遥测。
- API Key 仅存于本机状态目录，不进入日志、不进入前端产物。
- 应用不代替你下单，也不连接交易账户；所有交易决定与执行由你完成。

## 项目状态

当前为 `0.1.0` Beta，只支持 Windows x64、单用户、本地运行。行情面是 Binance USDⓈ-M 永续，执行面不接交易所。1.0 之前接口与数据库 schema 仍可能变化，升级前请备份 `.runtime/local-state/`。

## 参与贡献

欢迎 Issue 与 PR。提交前请确认：

1. Windows x64、Node.js 20+、pnpm 10，并已执行 `pnpm install`；
2. 对应域测试通过，跨端或边界改动跑完整的 `pnpm check`；
3. 遵循 [`AGENTS.md`](AGENTS.md) 的模块边界、代码洁癖与文档规则；
4. 不提交 `.runtime/`、密钥、个人数据或与本仓库无关的大文件。

使用 AI 辅助编写代码时，请在 PR 描述中披露，并确保你理解、复核过生成的代码。

## 安全

请通过 GitHub 仓库的 **Security → Advisories → Report a vulnerability** 私下报告安全问题，不要开公开 Issue。报告时请附影响版本、复现步骤、实际影响，并先移除密钥与个人数据。当前只支持最新版本。

## 赞助

如果 Prophex 对你有帮助，可以在应用内「设置 → 关于」扫码赞助。赞助不影响任何功能，Apache-2.0 许可照旧。

## 风险声明

Prophex 是研究与分析工具，不构成投资建议，也不承诺任何收益。它不连接交易账户、不自动下单。交易有风险，所有决定与执行由你自行负责。软件按 Apache-2.0 “按原样”提供。

## 许可

Apache-2.0。第三方组件的许可与说明见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) 与 [`notices/`](notices/)。
