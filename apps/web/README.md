# Prophex Web

Web 是 Prophex 的主界面（React 19 + TypeScript + Vite + KLineCharts 10）。它**不承载业务状态**，只经 HTTP / WebSocket 读写 Gateway 的运行态；任务事件是持久化 + seq 轮询续传，行情与触价提醒分别走独立 WebSocket，聊天流走 HTTP 流式响应。

## 页面

- **Workspace**
  - 左栏：自选、交易对搜索、添加/移除自选；拖动自选行或聚焦后按 Alt+↑/↓ 调整顺序；底轨常驻全局「行情库」入口与后台同步进度，冷启动且行情连通时呈现可关闭的非模态预热引导条。
  - 中栏：K 线图与浮层（overlay 工具、绘图、报告方案点位预览）；右侧留白是可持久化的视口状态（网关界面偏好），最多 80%，无设置入口。
  - 右栏研究坞：识别 / 分析 / 报告 / 会话。识别页基于本地已收盘 K 线扫描传统趋势线与通道、支阻与斐波那契、筹码峰、70% 价值区、高量带与锚定 VWAP、经典形态与波动率挤压、谐波及常规/隐性背离，支持画布虚线预览、一键全周期上图与带入会话追问；分析页完成后自动切往报告页签呈现新报告；报告页签承载单源方案投影卡与历史报告列表，点选卡片在画布预览点位，点「打开」进入整页买方精算作战单。
- **Research**：独立的一级战略研究工作台，切入后统一左栏变身为研究档案与生效基线视图，默认全市场 BTC 基准（可按需切换焦点标的）。首屏提供四柱等高免模型确定性大盘脉搏（含齐平微比例条与默认常展宽幅双图台，覆盖宏观水龙头含美联储净流动性与 10Y-2Y 利差、长周期筹码与时段流、历史周期基率与 Deribit 期权墙、内存全市场广度漏斗），异常信号行点选看图、右侧按钮发起研报；支持全维战略大盘研报（默认开启联网验真并收于数据源浮层）、三类战略专精、角色隔离战略基线卡（支持生效态在线保存证伪价与绑定本机触价提醒）以及右上角外部 SOTA 事实包复制与 JSON 导入；研报阅读页与战术报告共享 1260px 单张十字发丝线双栏版式、自动归档编号（`PX-SR` / `PX-TA`）、行内语义着色、一键「在会话中提问」（工作台会话原生引用 `res_...` 战略研报）、`DocumentExportMenu`（独立 HTML / Markdown / 桌面原生纵向 A4 PDF 或浏览器打印）与 `@media print` 纵向 A4 排版。
- **Settings**：模型配置、系统工具（语言、超时与刷新间隔、日志、迁移、诊断导出）、数据（行情数据覆盖检查与下载、本机状态目录路径复制与业务库完整性状态）、使用说明（只读双轨拓扑工作链路图、5 组使用情境高亮与实时就绪状态）与关于（版本迭代说明与赞助）。研究工作台、设置页、整页报告视图、会话面板、第三方许可原文均按需动态加载。

## 目录

```text
src/app/                    应用外壳、页面装配、按域组织的全局样式
src/generated/              由网关 OpenAPI 与 shared_constants.json 自动生成的跨端契约
src/ui/domains/             跨页面领域模块：analysis（离线卡与分析阶段）、chat（会话客户端与流类型）、report（报告客户端、导出、强调解析与数字格式）、research（研究客户端与壳层运行时契约）、settings（响应式设置存储、设置与行情数据客户端及壳层下载运行时）、trading-profile（交易偏好）、workspace（工作台 API 客户端、壳层战术任务运行时、方案设防 Hook 与 chart-panel K 线画布）
src/ui/domains/workspace/chart-panel/ K 线画布、与后端同口径的自定义指标、20 类绘图叠加层（含锚定 VWAP）、本机触价提醒浮层、报告方案只读投影
src/ui/pages/workspace/     工作台页面、会话面板、报告视图与控制器
src/ui/pages/research/      战略研究工作台（0-Token 态势舱、SVG 证据图、备忘录与战略基线卡）
src/ui/pages/settings/      设置页与候选模型无副作用探测
src/ui/notifications/       应用内通知上下文、视口与测试包装
src/ui/testing/             测试辅助（英文文案预加载、i18n 渲染包装、错误事实断言）
src/ui/patterns/document-export-menu/ 战术报告与战略研报共用的极简三项导出菜单（HTML / Markdown / 打印存 PDF）
src/ui/streams/             行情流、独立提醒事件流与任务状态上下文
src/ui/primitives/          基础组件
src/ui/lib/                 客户端、共享轮询调度器（可见性/网关在线态暂停与退避）、本机触价提醒同步存储与 Web Audio 提示音、界面偏好同步存储、文案、格式化、i18n
src/ui/tokens/              设计令牌真源
src/styles/                 生成的令牌样式
```

## 单跑方式

```powershell
pnpm gateway:dev            # 终端 1：启动 Gateway API（18432）
pnpm --filter web dev       # 终端 2：5174；/api 与 /health 代理到 VITE_PROPHEX_GATEWAY_ORIGIN
```

便携桌面版由 `Prophex.exe` 拉起 Gateway 并设置 `PROPHEX_SERVE_WEB=1` 与 `PROPHEX_DESKTOP_HOST=1`，同源托管预构建产物并在 `index.html` 中注入 `window.__PROPHEX_CONFIG__`（本地 token、日志级别、当前语言、桌面宿主标识）。桌面宿主模式下前端挂载 30px 无边框窗口栏与启动衔接白幕，并与桌面原生触价通知、提示音及托盘菜单同步；`pnpm dev` 是独立的 HMR 开发入口，固定 5174。

构建、测试与质检命令见根 [`README.md`](../../README.md) 与 [`AGENTS.md`](../../AGENTS.md) §3。

## 边界

- 页面目录之间不互相引用，共享模块沉入 `ui/domains` 或 `ui/lib`（由 maintainability 门禁检查）。
- 不直接访问数据库和本地文件，只经 `*-client.ts` 访问 Gateway；跨端闭集词表与业务常量引自 `src/generated/gateway-contracts.ts`，35 项指标目录与流派预设引自 `src/generated/gateway-indicator-contracts.ts`，核心写请求与响应契约分别引自 `src/generated/gateway-request-contracts.ts` 与 `src/generated/gateway-response-contracts.ts`（均由 `pnpm run contracts:generate` 自动生成并由 `gate:contract` 校验零漂移），其余复合响应形状在 `*-client.ts` 声明并由 `gate:contract` 对账字段与词表。
- 图表缺口按**游程**显示（首根开盘 + 根数 + 理由），`end` 由周期派生：单根只显示一个时刻，多根显示首根→末根；时刻用图表时区。网关声明是"缺在哪、为什么缺"的来源，前端用实际点交叉核对：`declared` = 有声明覆盖，`undeclared` = 有声明但没覆盖这段，`unverified` = 连声明都没有。自动补数只打 `declared` 的 `pending_fill`；行情源不可用时暂停补数，与弹层文案同源。
- 图表指标（含暂隐与副图高度）、触价提醒静音开关、画布视口与绘制辅助偏好（图层显隐、蜡烛宽度、对数坐标、OHLC 磁吸、连续绘制锁、抽屉最近工具）、右侧留白、聊天页签、工作台交易对/周期与冷启动行情预热引导忽略状态统一经 `/api/v1/ui-preferences` 持久化，前端通过 `useSyncExternalStore` 与 `BroadcastChannel` 保持同窗口及多标签页一致，本地用户改动在落库确认前不被服务端拉取覆盖；画布图层与报告执行方案的触价提醒状态经 `/api/v1/alerts` 读写，实时触发事件走独立提醒 WebSocket（`/api/v1/alerts/stream`）。
- 35 项画布技术指标目录、流派预设词表与参数边界全部派生自 `src/generated/gateway-indicator-contracts.ts`（含通道色带填充的 `BOLL` / `KC` / `VWAP` / `DC`、双态插值云带 `Ichimoku`、维加斯隧道填充 `EMA`、跟踪色带 `SuperTrend`、超买超卖极值着色 `RSI` / `MFI` / `StochRSI` / `KDJ` / `CCI`、四态柱体 `MACD`、双色动量柱 `AO` 及同源接管的 `DMI` / `SMA` / `BRAR` / `OBV` / `PVT` / `CR` / `EMV` / `SAR` / `CVD`），与后端量化引擎逐根同源。工作台支持「流派预设」（均衡全景 / 趋势突破 / 区间回归 / 量价裸K 四套正交组合）与同画布副图上限解耦的「自定义方案」（支持一键导入当前图表可见指标及 0 指标纯裸 K 模式）两种技术输入方式。
- 不持有 provider secret 的真实值（API 密钥仅存于 Gateway，设置页不回显，测试连接与刷新模型仅传递候选参数而不提前落库）；本地 token 由 Gateway 在返回 `index.html` 时注入（`window.__PROPHEX_CONFIG__`，仅用于 Gateway 鉴权），不进入构建产物。
- 如实展示运行时与行情可用性状态：本机已有缓存 K 线时离线仍直接渲染画布并标注缓存状态；无可用 K 线时中栏使用统一故障形态，原因交给文案。

## 设计约定

- 颜色 / 圆角 / 阴影 / 间距来自 `ui/tokens/design-tokens.json` 与生成的 `src/styles/tokens.css`；新颜色先加令牌再生成。
- 字体：`Geist Variable`（拉丁/数字）+ `Noto Sans SC Variable`（中文）+ `Geist Mono Variable`（等宽）经 `@fontsource-variable` 随包分发；令牌在 `design-tokens.json`，DOM 与 KLineCharts 画布文字同源，离线 HTML 导出内联同源 Geist `.woff2` 并以本机思源黑体 / `Microsoft YaHei UI` 作为中文回退栈，应用内打印保留完整无级中文字重。OFL-1.1 文本见 `notices/npm/@fontsource-variable/`。
- 选中分两族：行/卡族透明底 + 墨色叠加、无边框；胶囊族黑底白字（`Button variant="solid"`）。同族工具必须同形；工具轨是明确例外，复用同一组选中令牌但保持 24×24 方形工具钮。
- 图表上方每一行是固定高度；新控件只能进浮层或就地替换。
- 可访问名不许被兜底 `aria-label` 覆盖；有可见文字的按钮必须念出自己的文字。

页面结构、图表面板与完整设计约定见仓库根 [`AGENTS.md`](../../AGENTS.md)；端点契约以 `apps/web/src/ui/**/*-client.ts` 与网关路由为准。
