/** 「关于」页与版本迭代说明的英文词典。 */
export const EN_COPY_SETTINGS_ABOUT: Record<string, string> = {
  "双通道分析外壳常驻与全仓架构单源收口：战略研究、战术分析与历史下载统一收归壳层单飞运行，LLM/行情/宏观传输与设置缓存全链路合一，桌面壳与跨端契约全面加固。":
    "Shell-resident dual-channel analysis and full-stack single-source architecture: strategic research, tactical analysis, and historical downloads run under unified shell runtimes, LLM/market/macro transport and reactive settings caching are consolidated, and desktop plus cross-end contracts are hardened.",
  "双通道常驻与外壳级接管：战略研究（研报生成与宏观/广度/日线同步）、工作台战术分析与历史行情下载均纳入应用外壳单一运行时，切页、关弹窗或刷新自动接管运行态；广度扫描与日线补齐支持顶栏进度条与取消，跨标的后台任务终态自动推送全局通知。":
    "Shell-resident runtimes & automatic adoption: strategic research (memos plus macro/breadth/daily sync), workbench tactical analysis, and historical market-data downloads run inside unified app-shell runtimes that survive route switches, modal closes, and reloads; breadth scans and daily backfills show top progress banners with cancel controls, and background symbol completions push global notifications.",
  "动态分析窗口与 Anchored VWAP 升级：长周期自定义指标按需动态扩容分析窗口（最高 3000 根），Anchored VWAP 脱离 600 根窗口限制直接读取锚点全量闭盘历史，服务端权威定锚提醒并在画布渲染 ±1σ 虚线包络。":
    "Dynamic analysis window & Anchored VWAP upgrade: long-period custom indicators dynamically expand the analysis window up to 3,000 bars; Anchored VWAP reads full local closed history beyond 600 bars with authoritative server-side alert anchoring and dashed ±1σ canvas envelopes.",
  "全链路传输、停机与响应式存储收口：后端 LLM 重试/JSON 解析/SSRF 与响应上限、行情/宏观上游错误分类与 NO_PROXY 代理池、多通道优雅停机信号与周期线程收口为统一基础设施；前端建立响应式 Settings Store，保存设置零多余 GET 并同步多标签页；桌面壳支持端口环境变量与守护看门狗状态提示。":
    "Unified transport, shutdown & reactive settings store: backend LLM retries/JSON parsing/SSRF/response caps, market/macro error classification and per-URL NO_PROXY pooling, graceful multi-stream shutdown, and periodic workers share unified infrastructure; frontend introduces a reactive Settings Store with zero redundant GETs and multi-tab sync; desktop honors port env vars and surfaces supervisor watchdog notices.",
  "结构化契约与单源常量收口：方案结构扣分、战略研报顶层坐标、偏好键、附件限制、下载根数范围与工作流默认值全面由单一契约真源生成消费，清理冗余兼容垫片与重复实现。":
    "Structured schemas & single-source constants: plan structure penalties, strategic memo coordinates, preference keys, attachment limits, download bar bounds, and workflow defaults are generated from one contract source with legacy shims and duplicate definitions removed.",
  "开源社区入口：「设置 → 关于」新增 GitHub 仓库 Star、问题反馈与版本下载直达外链（桌面便携版自动唤起系统浏览器），不引入任何遥测或弹窗打扰。":
    "Open-source community links: adds direct GitHub Star, Issues, and Releases links under Settings → About (opening in the system browser on desktop) with zero telemetry or modal interruptions.",
  "分析切换、下载与停机可靠性：修复战略研报与同步任务切页丢失或折叠不可见、关闭行情库弹窗中断探测或删库未刷新态势舱、POST 发起途中切标的状态错乱、404 无限轮询、评估器重试进度回跳、桌面退出遇活跃流卡顿 5 秒，以及设置页探测未完成时跨页弹通知与提醒静音同步竞态。":
    "Navigation, download & shutdown reliability: fixed strategic memo and sync job loss on route switches or collapsed pillars, earliest-probe loss or stale cockpit after modal close/delete, mid-POST symbol-switch races, infinite 404 polling, retry stage jumps, 5-second desktop shutdown hangs on open streams, cross-page settings probe toast leaks, and alert-mute persistence sync races.",
  "前后端口径、数值精度与数据健壮性：修复 RR 边界 1.196 舍入矛盾、科学计数法区间解析、低价币筹码分桶精度丢失、现货 404 未缓存、同端口换节点宏观地区冷却卡滞、个人决定印章切报告残留、对数坐标谐波/斐波那契偏移、广度强弱阈值不一致及累计量能/ROC 预热偏差。":
    "Cross-end parity, precision & data robustness: fixed RR 1.196 rounding contradiction, scientific-notation range parsing, micro-cap volume profile precision collapse, uncached spot 404s, sticky macro region cooldowns after same-port node switches, stale personal decision stamps across reports, log-scale harmonic/Fibonacci offsets, breadth threshold mismatches, and cumulative-flow/ROC warmup drift.",
  "架构收敛与运行可靠性提升：提醒独立通道与桌面双语启动链路上线，轮询与状态管理统一收口，后台任务、行情与文案契约全面加固。":
    "Architecture consolidation and runtime reliability: dedicated alert delivery and fully bilingual desktop startup, unified polling and state ownership, plus hardened task, market-data and copy contracts.",
  "提醒事件独立通道：触价提醒改走专用 WebSocket 通道，不再占用行情流客户端名额；桌面托盘与系统通知按当前界面语言渲染，启动失败、托盘与导出文案全量双语。":
    "Dedicated alert channel: price alerts now use a separate WebSocket endpoint instead of occupying market-stream client slots; tray, notifications and startup failures render in the active language with complete desktop bilingual copy.",
  "轮询与页面结构收口：工作台、研究与设置页面的轮询统一纳入共享调度器，页面隐藏或网关离线时暂停非关键轮询并在恢复后补跑；图表属性按数据、画布对象、指标与交互回调分组，大页面状态钩子拆分，减少无关重渲染。":
    "Unified polling and page structure: workspace, research and settings polling share one scheduler that pauses non-critical polls while hidden or offline and catches up on resume; ChartPanel props are grouped into data, objects, indicators and interaction groups, with oversized page hooks split to cut unrelated re-renders.",
  "桌面语言跟随网关：首次无语言记录时按系统语言兜底，此后跟随网关保存的界面语言并持久记忆；桌面壳不再伪装网页来源连接提醒通道。":
    "Desktop language follows the gateway: system locale is used only until a gateway language is known, after which the saved interface language is remembered; the shell no longer spoofs a browser Origin when connecting to the alert channel.",
  "连通性与后台稳态：任务状态快照由单写线程按序落盘，慢盘不再阻塞任务查询与取消；行情流、提醒评估与消息推送解耦，离线缺口按标的首帧独立补核；全链路统一显式时钟与并发单飞原语。":
    "Connection and background stability: task snapshots are written in order by a dedicated writer thread so slow disks no longer block queries or cancellation; market streaming, alert evaluation and event delivery are decoupled with per-symbol offline gap checks; services share explicit clocks and single-flight primitives.",
  "依赖、运行时与契约加固：前端工具链与 Python 运行时依赖升级至最新稳定兼容版本，运行时包预编译并支持固定位置多源校验回退；API 响应契约扩展生成覆盖全部路由，技术指标与成交量分布补齐跨端逐行参考值校验。":
    "Dependencies, runtime and contracts: front-end tooling and Python runtime dependencies are upgraded to the latest compatible stable releases; precompiled runtime bundles fall back across pinned sources; generated API response contracts cover all routes, and indicators plus volume profile gain cross-language row-by-row reference checks.",
  "文案与错误：修复错误信封、请求体超限与非法 Host 等传输层拒绝在英文界面下仍显示英文或中文不一致的问题，访问日志降为调试级别；工具失败结果保留错误码与参数，英文视图不再丢失具体原因。":
    "Copy and errors: localized transport rejections (error envelope, oversized body, invalid Host), lowered access logs to debug level, and preserved error codes plus parameters in tool failures so English views keep concrete reasons.",
  "触价提醒与行情：修复提醒评估挂在行情帧监听上导致的生命周期耦合，收敛五条触发路径为单一完成函数；行情流只负责接收与分发，客户端断线重连与离线越界核查保持独立。":
    "Alerts and market data: collapsed the five alert trigger paths into one completion path and removed alert evaluation from market-stream listeners; market streaming now only receives and distributes data while reconnect and offline crossing checks stay independent.",
  "后台与安全：任务、事件与存储锁不再跨 SQLite I/O；存储协议按业务域拆分，巨类按职责组合收口；本地服务 Host/Origin 校验收窄并保留桌面 IPC 与回环端口；桌面便携版补充 Python/Rust 第三方许可文本与依赖审计。":
    "Background and security: task, event and storage locks no longer span SQLite I/O; storage protocols split by domain and oversized classes decomposed into explicit collaborators; local Host/Origin checks tightened while preserving desktop IPC and loopback ports; portable desktop includes complete Python/Rust third-party notices and dependency audits.",
  "Prophex 是一个本地优先、开源的 AI 交易分析工作台：把盘面里的线索组织起来，把结论背后的理由展开，让你更清楚地作出自己的决定。":
    "Prophex is a local-first, open-source AI trading analysis workbench: it organizes the clues on your chart, lays out the reasoning behind conclusions, and helps you make your own decisions with a clearer view.",
  "事实、解释与决定各有位置：指标与结构由代码按明确规则计算，多空论据各自成段，报告交代条件、反证与失效路径。":
    "Facts, interpretations and decisions each have their place: indicators and structure are computed by code with explicit rules, bull and bear arguments stand in their own sections, and reports state conditions, counter-evidence and invalidation paths.",
  "把画布上的线与写下的理由放进会话就能继续追问；数据缺口、降级与溯源会留在报告里，信息不够时暂缓决定也是合理结果。":
    "Draw the levels, write down the reasoning, and the session can keep probing them; data gaps, degradations and provenance stay in the report, and holding off on a decision when information is thin is a fair outcome.",
  "它不连接交易账户、不自动下单；交易数据保存在本机，Apache-2.0 开源，规则可以沿源码核对。":
    "It connects to no trading account and places no orders; trading data stays on this machine, the source is Apache-2.0, and every rule can be checked in code.",
  新增功能: "New features",
  体验优化: "Improvements",
  问题修复: "Bug fixes",
  "研究长任务全面异步化、全链路性能深度加速与桌面原生另存为导出上线，并系统性加固触价提醒、画布、会话与便携运行稳态。":
    "Moves research sync tasks to cancellable background jobs, delivers deep end-to-end performance acceleration and native desktop Save As export, and hardens alerts, canvas, chat, and portable runtime stability.",
  "研究长任务异步化与进度可控：宏观同步、全市场广度扫描与日线补齐收口为单飞后台任务，实时呈现逐源进度并支持随时取消，默认按新鲜度增量刷新且提供二次确认的强制全量重拉。":
    "Async research sync jobs & progress control: macro sync, market-wide breadth scans, and daily history backfills run as single-flight background jobs with live per-source progress, cancellation, incremental freshness refresh by default, and confirmed full force-resync.",
  "全链路响应与画布流畅度加速：重构数据库索引、行情单事务写入、事后核验增量缓存与指标/识别热路径；左侧自选实时跳价与聊天流式 Markdown 改用增量订阅与帧合并，高频跳价、长文流式输出、锚定 VWAP 叠加层与断流增量同步显著更流畅。":
    "End-to-end responsiveness & chart smoothness: optimizes SQLite indexes, single-transaction market writes, incremental outcome-replay caching, and indicator/recognition hot paths; upgrades watchlist live quotes, streaming Chat Markdown, anchored VWAP overlays, and tail sync to incremental subscriptions and frame batching for smooth high-frequency updates.",
  "桌面冷启动、托盘同步与便携包瘦身：便携桌面壳改为网关与 WebView 并行启动并通过就绪信号即时交接，后台托盘状态合并为单请求同步且按需重绘，同时精简便携 Python 运行时中的无用标准库与 GUI 组件。":
    "Faster desktop boot, unified tray sync & slimmer portable runtime: launches the gateway in parallel with WebView initialization using an instant readiness handshake, consolidates background tray polling into one summary request with diffed redraws, and strips unused standard-library and GUI modules from the portable Python runtime.",
  "桌面原生另存为导出与目录直达：桌面便携版导出 HTML / Markdown 接入系统另存为对话框，默认落点便携 data/exports/ 并记住上次手动选择的保存目录（同步覆盖 PDF 导出，成功提示回显落盘路径），支持桌面端 Ctrl+P 直通原生 PDF 并同步弹出路径或失败提示，诊断页支持一键打开数据目录。":
    "Native desktop Save As export & folder shortcut: HTML, Markdown, and PDF exports use the Windows Save As dialog defaulting to portable data/exports/ while remembering the last manually chosen folder, echo the saved path in notifications, route desktop Ctrl+P directly to native PDF export with matching path/error toasts, and add an Open data folder action in Diagnostics.",
  "长任务、工作台与桌面运行稳态：修复触价提醒缓存回退与离线设防前影线误报、断流增量同步跨洞拼接、自选排序闪烁旧价、会话流式报错残留草稿、英文报告导出词典漏载、研究与下载轮询锁死及强制补齐失效，以及桌面并发启动交接、托盘乱序重绘、原生保存长路径与 Ctrl+P 重入问题。":
    "Long-task, workbench & desktop resilience: fixes price-alert cache staleness and pre-arming offline wick false triggers, disjoint tail-sync hole stitching, watchlist reorder stale-price flashes, lingering chat draft resurrection on stream errors, missing English copy during cross-language exports, polling locks and forced daily refill bypasses, plus parallel desktop boot handoff, out-of-order tray redraws, long-path Save As dialogs, and Ctrl+P reentrancy.",
  "几何读数、指标精度与核验一致性：修复日内坍缩平行通道投影偏移、极端插针滑出滚动窗口后的指标浮点漂移（MFI / VR / BRAR / CR / VWAP / CVD / CCI）、事后核验缓存指纹失配与删库联动清理、对数坐标与斐波那契溢出保护，以及并发取消时的任务池回收链路。":
    "Geometry, indicator precision & outcome replay consistency: fixes collapsed parallel-channel projection offset, sliding-window floating-point drift after extreme spikes exit (MFI / VR / BRAR / CR / VWAP / CVD / CCI), outcome-replay cache fingerprinting and market-store delete invalidation, log-scale and Fibonacci overflow guards, and prompt thread-pool shutdown on cancellation.",
  "上线一级战略研究工作台与会话持仓推演工具，统一双报告版式、导出打印与全站视觉语言，并补齐站内工作链路说明。":
    "Introduces the top-level Strategic Research Studio, in-trade Chat simulation tools, and an in-app workflow guide while unifying report layouts, export/print, and app-wide visual design.",
  "战略研究工作台：新增一级「研究」模式，免模型呈现宏观流动性、长周期筹码、期权墙与全市场广度四柱脉搏及宽幅双图台。":
    "Strategic Research Studio: adds a top-level Research mode with a model-free 4-pillar market pulse and twin chart desk covering macro liquidity, long-range volume profile, option walls, and market breadth.",
  "战略研报：支持直接发起全维大盘研报与三类专题深研，默认开启联网交叉验真，并可带入工作台会话追问与引用。":
    "Strategic memos: start panoramic briefings or three focused research lenses directly with web cross-verification enabled by default, ready to open or reference in Workbench Chat.",
  "战略基线与外部 AI 桥接：研报基线可设为生效、在线修订证伪价并绑定触价提醒，按角色隔离注入战术分析，并支持外部 AI 导回研报。":
    "Strategic anchors & external AI bridge: activate anchors with editable invalidation price alerts and role-isolated tactical injection, plus deterministic snapshots for importing external AI memos.",
  "持仓推演、报告印章与自动归档编号：会话新增成稿差分、移损/分批止盈/加仓试算与市场广度工具；战术报告新增个人执行决定印章，双报告新增按日单调只读编号（PX-TA / PX-SR）贯穿报头与全部导出格式。":
    "In-trade drills, decision stamp & archival numbers: Chat adds report-to-now diffs, stop/TP/scale-in calculations, and market breadth tools; tactical reports add a personal decision stamp, and both report types gain automatic daily read-only serial numbers (PX-TA / PX-SR) across headers and exports.",
  "站内使用说明：设置页新增只读「使用说明」分栏，以单色双轨拓扑蓝图、5 组使用情境高亮与实时就绪状态梳理全套主观交易工作链路。":
    "In-app User Guide: adds a read-only User Guide tab in Settings featuring a monochrome two-rail workflow blueprint, five usage scenario highlights, live readiness indicators, and direct workspace navigation.",
  "双报告与导出统一：战略研报与战术报告对齐双栏账本版式与克制的行内语义着色，共用三项「导出」菜单（HTML / Markdown / 打印或存为 PDF）；桌面便携版接入 WebView2 原生纵向 A4 PDF 导出。":
    "Unified reports & export: aligns strategic memos with tactical reports on one two-column layout, restrained inline emphasis, and a shared three-item Export menu (HTML / Markdown / Print or Save as PDF), with native WebView2 portrait A4 PDF export in the portable desktop edition.",
  "全站视觉统一：以单张白纸与发丝线语言统一左侧栏、设置全页与弹窗、工作台画布与右栏及会话面板，切换页签零跳动。":
    "App-wide visual unity: brings the left rail, Settings tabs and modals, chart canvas, right dock, and Chat onto one cohesive single-sheet hairline design with zero tab-switch layout shift.",
  "工作台交互精修：精简画布控制条与自动识别分类工具条、卡片标题分层不截断，分析底栏贴底、会话上下文容量移至右栏且支持引用战略研报。":
    "Workbench refinements: streamlines the chart toolbar, separates recognition category tabs from the list toolbar with unwrapped card titles, pins the analysis footer, moves the Chat context meter right, and supports referencing strategic memos.",
  "行情库全局入口与分层预热：行情数据浮层提升至全局壳层，左侧栏底轨常驻「行情库」入口与后台同步进度，支持非模态冷启动预热条、单标的下载范围与常用大周期（1h/4h/1d/1w）快速预热，研究态势舱、自动识别空态与画布缺口浮层均可一键直达。":
    "Global market data store & layered warmup: elevates the Market Data modal to the app shell with a bottom-left sidebar status and live sync progress trigger, adds a dismissible cold-start warmup strip, single-symbol scope, and fast core higher-timeframe warmup (1h/4h/1d/1w), plus direct inline entry points from the Research Cockpit, Recognition empty states, and the chart gap popover.",
  "数据源韧性与归档加速：现货对照优先走免 451 公开行情镜像并保留主站回退，15m/30m/1h 长历史批量下载接入 Binance Vision 月度静态归档加速，跨资产宏观支持 Yahoo 双主机切换、请求节拍与 Stooq 尽力冷备，网络诊断细化 451 节点避坑与混合端口提示。":
    "Data-source resilience & archive acceleration: spot cross-checks prefer the region-neutral public market mirror with primary fallback, long-range 15m/30m/1h bulk downloads accelerate via Binance Vision monthly archives, cross-asset macro adds Yahoo dual-host failover, request pacing and best-effort Stooq CSV fallback, and network diagnostics surface actionable HTTP 451 region and mixed-port guidance.",
  "全市场广度与双语校验：修复资金选美扫描字段错配与枚举映射，引入独立未扫描态与受控并发拉取，替换失效跨资产数据源并过滤联网外语噪音。":
    "Market breadth & localization: fixes breadth scanner ticker-key and tag-label mismatches, adds an explicit unscanned state with bounded concurrency, replaces the broken cross-asset feed with fallback support, and filters noisy web snippets.",
  "导出与打印保真：修复双报告 PDF 纵向 A4 页边距、滚动条、末页灰底、空白工作台泄露、跨页大片空白、多周期分组头对齐与目标表拆行，打印态盘面读数自动双栏并带编号文件名与报头编号印记，统一 PDF/HTML 默认折叠底部抽屉并附纸面提示，清理研报强调反引号与孤立残片，修复中文张力提示英文枚举泄露并补齐 HTML 字体内嵌。":
    "Export & print fidelity: standardizes portrait A4 margins, fixes PDF print scrollbars, trailing grey backdrop, blank workbench leaks, mid-page voids, multi-timeframe header alignment, and split target tables, formats print market readings in two columns with serial-numbered filenames and masthead badges, defaults bottom drawers to collapsed in HTML and PDF with print notices, strips backticked/dangling emphasis tokens, localizes Chinese strategic tension copy, and embeds fonts in standalone HTML.",
  "方案盈亏比与风控护栏：引入未收盘影线触损与 0.5 ATR 噪声区现价复核保护，拆分已突破待回抽与跑飞错过状态，统一候选菜单与主预案赔率展示。":
    "Plan R:R & risk guardrails: adds forming-bar stop-breach and sub-0.5 ATR noise-zone live-pricing guards, splits awaiting-retest and runaway missed breakout states, and unifies planned R:R display across resting plans and the candidate menu.",
  "界面状态与布局：修复图表涨跌失色、工具轨角标重叠、会话容量浮层裁切、报告双横线、状态圆点误色与流式草稿覆盖问题。":
    "UI state & layout fixes: fixes missing chart/warning colors, tool-rail triangle overlap, clipped Chat context popover, double report footer lines, miscolored model status dot, and streaming draft overwrites.",
  "Windows 启动权限与进程稳态：修复 64 位 Windows 下令牌 SID 截断导致计算机名与用户名相同时锁死 .token / encryption.key 权限的问题，支持异常 ACL 无损自动自愈与如实报错，并在桌面壳读取令牌失败时即时回收网关子进程。":
    "Windows startup permissions & process stability: fixes 64-bit token SID handle truncation that locked .token and encryption.key when computer name matched username, adds lossless in-place ACL self-healing with honest error reporting, and terminates the gateway child cleanly if desktop token read fails.",
  "新增 Tauri v2 免安装便携桌面版与托盘提醒守护，上线大周期盘中异动监测、双盲辩论与会话交易工具，全面对齐中英文报告、核验与长时运行稳态。":
    "Adds the Tauri v2 portable desktop edition with tray alert monitoring, higher-timeframe intrabar shock tracking, double-blind debate and chat trading tools, while aligning bilingual reports, outcome replay and long-running stability.",
  "桌面版：提供免安装便携包，内置独立 Python 运行时、网关与前端，解压双击 Prophex.exe 即可使用，无需安装 Node.js 或 Python。":
    "Desktop: a portable package bundles its own Python runtime, gateway and frontend; unzip and double-click Prophex.exe, with no Node.js or Python installation required.",
  "提醒：关闭窗口默认隐藏到系统托盘，已设防触价提醒继续监控；触发时发送 Windows 原生通知并播放提示音，托盘图标显示未读与已设防状态。":
    "Alerts: closing the window hides it to the system tray while armed price alerts keep watching; triggers raise native Windows notifications with a chime, and the tray icon reflects unread and armed counts.",
  "托盘菜单：可查看最近触发、全部标为已读、切换提醒静音、打开数据目录与退出。":
    "Tray menu: view the latest trigger, mark all as read, mute alert sound, open the data folder and quit.",
  "盘中异动监测：大周期分析在保持已收盘结构口径的同时，独立呈现当前未收盘 K 线的盘中异动与结构刺破状态，并在自动识别卡片标注「盘中刺破/盘中受测」。":
    'Intrabar shock monitoring: higher-timeframe analysis preserves closed-bar structure while separately surfacing forming-bar shocks and structural breaches, and recognition cards display read-only "Intrabar breach / tested" badges.',
  "会话交易工具：会话助手新增只读工具，可直接查询本机已设防/已触发触价提醒、当前自选与最新行情快照，并复用确定性规则实时测算参考仓位与单笔最大亏损。":
    "Chat trading tools: the assistant gained read-only tools to inspect local armed/triggered price alerts, the current watchlist with live snapshots, and deterministic position-sizing and max-loss estimates.",
  "窗口：无边框顶轨提供最小化、最大化、隐藏到托盘，双击顶轨切换最大化；启动过渡页在网关就绪后交接工作台。":
    "Window: a frameless top rail offers minimize, maximize and hide-to-tray, double-clicking it toggles maximize, and a startup transition page hands over to the workspace once the gateway is ready.",
  "数据：便携版把业务数据、日志与 WebView 缓存放在程序同级 data/，升级前整体备份即可迁移。":
    "Data: the portable edition keeps business data, logs and the WebView cache in a sibling data/ folder; back up that folder before upgrading.",
  "报告版式：统一中英文报告列对齐与容器响应式布局，情绪轨道、信号条、多周期读数表与空间价位尺在英文长标签下不再挤压错位。":
    "Report layout: aligned bilingual report columns and responsive containers so sentiment tracks, signal meters, multi-timeframe tables and the spatial price ladder stay clean under longer English labels.",
  "导出与单复数：Markdown 导出默认跟随报告自身语言并补齐仓位单位与合规加粗语法，英文界面补齐单复数、术语与全角标点一致性。":
    "Export & copy: Markdown export now defaults to the report's own language with proper bold syntax and position units, and English UI copy aligns singular/plural forms, terminology and punctuation.",
  "对数坐标：图表切换对数坐标后，斐波那契标签与发送给分析的几何读数同步按对数比例计算，保持所见即所得。":
    "Log scale: when the chart switches to logarithmic scale, Fibonacci labels and the geometry readouts sent to analysis both use logarithmic proportions for exact visual parity.",
  "多空论证与成本：多空反驳改为双盲并行推演，终审角色显式裁决多空双方最核心硬伤，并重构共享提示词前缀缓存与紧凑序列化以降低分析耗时与 Token 成本。":
    "Debate & efficiency: bull/bear rebuttals run in parallel double-blind waves, the judge explicitly rules on each side's core fatal flaw, and an immutable shared prompt prefix with compact JSON cuts latency and token cost.",
  "自动识别与评估：自动识别结果（含最高参考周期高分结构）作为只读结构参考融入宽视野目标阶梯且严守手绘主权；波动率与衍生品拥挤度采用滚动自分位（不足 30 根自动回退固定阈值）并按三族去共线性投票。":
    "Recognition & assessment: auto-recognized structures (including top higher-reference structures) feed the wide target ladder as read-only references without overriding manual drawings; volatility and crowding use rolling self-percentiles (fixed fallback below 30 bars) with three-family momentum voting.",
  "画布撤销与提醒衔接：撤销刚删除的手绘资产时，原绑定提醒会以「已暂停」状态一并恢复，需手动点「重新启用」后才重新布防，防止撤回瞬间误触发。":
    "Canvas undo & alert safety: undoing a deleted drawing restores its linked alerts in a paused state so they do not misfire before you explicitly re-arm them.",
  "事后路径核验与高频流畅度：报告核验新增默认分批止盈综合 R 辅助读数（两档 50%/50%、三档 40%/30%/30%，不覆盖主结论）；高频实时跳价改为叶节点直订，避免工作台整页重渲染。":
    "Post-hoc replay & live-price smoothness: report verification adds a secondary blended partial-TP R reading (50%/50% for two targets, 40%/30%/30% for three, leaving the primary status intact), and live price ticks now update leaf price readouts without re-rendering the whole workspace.",
  "工作台：修复窗口控制命令在远端页面被权限拦截，导致最小化、最大化与关闭到托盘无响应的问题。":
    "Workspace: fixed window-control commands being blocked by permissions on the remote page, which left minimize, maximize and hide-to-tray unresponsive.",
  "启动器：移除旧的本地控制脚本与后台守护进程，网关生命周期统一由桌面壳托管。":
    "Launcher: removed the legacy local control scripts and background supervisor; the desktop shell now owns the gateway lifecycle.",
  "英文报告链路：补齐技术结构、指标读数、信号依据、量价叙事与衍生品证据的英文生成，消除英文报告中的中文混入。":
    "English report pipeline: localized technical structure, indicator summaries, signal bases, price-action narratives and derivatives evidence so English reports stay free of Chinese leaks.",
  "英文审计与截断：修复英文句末价格漏审、小数点误截断摘要、双连字符破折号误标红，以及否定表述被误判为致命降级的问题。":
    "English audit & truncation: fixed sentence-final price extraction, decimal-point summary cuts, prose double-hyphen false emphasis and negated info notes triggering fatal degradation.",
  "触价提醒：修复未收盘大周期影线误触发即触提醒、收盘提醒在重连离线核查时被未收盘现价误判、多标的断流重连漏检及高频跳价逐笔落盘问题。":
    "Price alerts: fixed unclosed higher-timeframe wicks misfiring touch alerts, unclosed prices falsely triggering offline close alerts, multi-symbol reconnect gap misses and per-tick disk flushes.",
  "会话与设置：修复并行工具调用中途取消后后续轮次持续报错的问题，并修复模型未在远端清单返回时设置页缺失告警不显示的问题。":
    "Chat & settings: fixed cancelled parallel tool calls breaking subsequent turns with provider errors, and restored missing-from-/models alerts on the settings page.",
  "分析与报告数据：修复均线读数与收盘价契约、跨指标背离漏检、低价币扣分归零、斐波那契最近档位与楔形交点读数、历史引用卡预案及空间价位尺千分位与科学计数解析问题。":
    "Analysis & report data: fixed moving-average and close-price readouts, cross-indicator divergence masking, low-price token formatting, Fibonacci nearest-level and wedge apex readouts, reference-card resting plans, and comma/scientific price ladder parsing.",
  "识别与数据校准：修复极端插针筹码桶上限、多空隐性背离冲突、头肩形态失效判定、箱体择优、斐波那契采纳锚点、谐波择优、OI 与 K 线时间戳对齐、期现流缓存与报告数值审计口径问题。":
    "Recognition & data calibration: capped extreme-wick volume buckets, resolved opposing hidden-divergence conflicts, added head-and-shoulders invalidation, global range-box scoring, Fibonacci adopt anchors, minimum-error harmonic selection, OI-kline timestamp alignment, spot-perp caching and report number auditing.",
  "长时稳态：加固本地行情库连接池淘汰与定期 WAL 归并、衍生品 90 天保留清理、任务队列异常收口与优雅关机恢复，以及桌面壳启动重入保护与行情流心跳断连检测。":
    "Long-running stability: hardened market-store pool eviction and periodic WAL checkpoints, 90-day derivative point retention pruning, task queue closeout and graceful shutdown recovery, plus desktop boot reentrancy guards and market-stream heartbeat disconnect detection.",
  "界面状态诚实性与安全：修复自动识别切换周期空态闪现、待观察方案提醒文案、提醒初始化失败静默吞错、画布与会话通知条缺少手动关闭、发送中覆盖新草稿、2 轮会话摘要截断与英文标记混入，以及诊断包嵌套日志敏感字段脱敏问题。":
    "UI honesty & diagnostics safety: fixed recognition empty-state flashes on timeframe switches, resting-watch alert copy, silent alert bootstrap errors, missing dismiss buttons on canvas/chat banners, draft overwrite during send, two-turn compaction slicing and English markers, plus recursive redaction of nested secrets in exported diagnostics.",
  "识别补上 70% 价值区，报告、画布与提醒在异常状态下如实呈现。":
    "Recognition gains the 70% value area, and reports, canvas and alerts stay honest when data is degraded.",
  "识别：新增 70% 价值区（VAH–VAL）带，与 POC、高量带一起给出筹码分布读数。":
    "Recognition: a new 70% value area band (VAH–VAL) joins POC and high-volume nodes in the volume profile readout.",
  "报告：首屏增加快照与结构坐标，筹码峰与价值区分行展示；无数据栏时收为单栏，展开详情双栏对齐。":
    "Report: the first screen gains a snapshot bar and a structural coordinate strip, HVN and value-area rows are split, the body collapses to one column without a data rail, and expanded details align in two columns.",
  "画布：行情源未确认时显示等待卡片，有本地缓存直接出图；断流后保留已画图表，单品种失败不再关闭全局画布。":
    "Canvas: a waiting card shows until the market source is confirmed, cached bars render immediately, the drawn chart survives a dropped stream, and a single-symbol failure no longer closes the global canvas.",
  "提醒：行情未就绪时显示「待行情恢复」；画布资产更新或删除、报告删除后同步清理关联提醒。":
    'Alerts: show "Awaiting live feed" while the market is not ready, and clean up bound alerts when a canvas asset is updated or deleted or a report is removed.',
  "行情下载：面板打开时接续已在运行的任务，取消按请求反馈，不再把 409 当成失败。":
    "Market data download: adopt a download already running when the panel opens, treat cancel as a request, and stop reporting a 409 as a failure.",
  "会话：断线重连按序号去重，溢出与错误事件如实送达。":
    "Session: deduplicate replayed events by sequence after a reconnect, and deliver overflow and error events as they are.",
  "首个可用版本：盘面研究、多空论证与可追问的报告在同一条链上。":
    "First usable release: chart research, bull-versus-bear argumentation and question-ready reports on one chain.",
  "工作台：K 线画布（35 种指标、20 种绘图对象）与本地行情库，覆盖 Binance USDT 永续 11 档周期。":
    "Workbench: a candlestick canvas (35 indicators, 20 drawing tools) with a local market store covering 11 timeframes of Binance USDT perpetuals.",
  "分析：确定性指标计算与多空论证管线，报告结构化呈现并交代数据缺口与溯源。":
    "Analysis: deterministic indicator computation and a bull/bear argumentation pipeline; reports are structured and disclose data gaps and provenance.",
  "会话：围绕画布、行情与历史报告的只读追问；给定本金与单笔风险可计算参考仓位。":
    "Session: read-only questioning around the canvas, market data and past reports; reference position sizing from account capital and risk per trade.",
  "边界：不连接交易账户、不自动下单；本地优先，Apache-2.0 开源。":
    "Boundaries: no trading-account connection and no order placement; local-first and Apache-2.0 open source.",
};
