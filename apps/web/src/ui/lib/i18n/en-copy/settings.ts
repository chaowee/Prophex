/** 设置页的英文面。键 = 组件/数据表里的中文字面量（zh 定稿面）。 */
export const EN_COPY_SETTINGS: Record<string, string> = {
  // --- 设置页骨架（SettingsPage） ---
  "正在加载设置…": "Loading settings…",
  设置加载失败: "Failed to load settings",
  重新加载: "Reload",
  恢复默认: "Restore defaults",
  放弃更改: "Discard changes",
  "保存中…": "Saving…",
  保存更改: "Save changes",
  保存设置: "Save settings",
  已存储的设置这次有一段落没有读出来: "One stored settings section could not be read this time",
  "读不出来的那一段按默认值显示。本轮启动没有回写库里那一行，但在这一页点保存会覆盖掉；失败原因见 Gateway 日志的 gateway.settings。":
    "The unreadable section shows default values. This startup did not write back to that row; saving on this page will overwrite it. The failure reason is in the gateway log under gateway.settings.",
  // --- 系统面板 ---
  语言: "Language",
  输出与提示词语言: "Output & prompt language",
  "决定分析输出、角色提示词与界面文案的语言。": "Sets the language of analysis output, role prompts and the interface.",
  交易: "Trading",
  "默认单笔风险（%）": "Default risk per trade (%)",
  "每次分析预填这个值；本次分析可以在右栏覆盖它。":
    "Pre-filled for every analysis; this run can override it in the right rail.",
  常规与同步: "General & sync",
  刷新与同步: "Refresh & sync",
  超时保护: "Timeout protection",
  "推荐 {seconds} 秒": "{seconds}s recommended",
  "排队超时（秒）": "Queue timeout (s)",
  "DeepSeek 请求超时（秒）": "DeepSeek request timeout (s)",
  单次调用: "single call",
  "分析全局超时（秒）": "Analysis global timeout (s)",
  硬截止: "hard deadline",
  "网关状态同步间隔（秒）": "Gateway status sync interval (s)",
  侧栏自选与诊断状态的后台同步周期: "Background sync period for the sidebar watchlist and diagnostics",
  // --- 数据面板 ---
  行情数据: "Market data",
  数据源: "Data source",
  检查与下载: "Check & download",
  "覆盖缺口与库占用。": "Coverage gaps and store usage.",
  覆盖检查与下载: "Coverage check & download",
  数据与隐私: "Data & privacy",
  "本机 SQLite": "Local SQLite",
  数据存放: "Storage",
  本机状态目录: "Local state directory",
  复制路径: "Copy path",
  "停机后复制该目录即可完整备份业务库、行情库、设置与日志。":
    "Stop the gateway and copy this directory to back up the business database, market stores, settings and logs.",
  "正在读取状态目录路径…": "Reading the state directory path…",
  "这次没读到状态目录路径：{detail}": "Could not read the state directory path: {detail}",
  业务库完整性: "Business database integrity",
  异常: "Issue detected",
  "检测中…": "Checking…",
  运行时状态: "Runtime status",
  "本机 SQLite 业务库读写与完整性自检通过。": "Local SQLite business database read/write and integrity checks passed.",
  "正在读取许可全文…": "Loading license texts…",
  "这次没读到许可全文。": "Could not load the license texts this time.",
  "项目许可 · Apache-2.0": "Project license · Apache-2.0",
  "zlib · zlib 许可": "zlib · zlib license",
  "Tcl/Tk · BSD 风格": "Tcl/Tk · BSD-style",
  "SQLite · 公有领域": "SQLite · Public domain",
  "Microsoft VC runtime · 专有再分发条款": "Microsoft VC runtime · Proprietary redistribution terms",
  "其余组件的许可全文随 vendor/wheels 与 vendor/python 分发；上表已逐项标注许可名。":
    "Full license texts of the remaining components ship with vendor/wheels and vendor/python; the table above names each license.",
  查看说明: "Details",
  密钥存储: "Key storage",
  发送给模型的内容: "What is sent to the model",
  // --- 诊断面板 ---
  诊断与维护: "Diagnostics & maintenance",
  当前诊断: "Current diagnostics",
  "这次没刷新成功，显示的是上一次读到的诊断。": "This refresh failed; showing the last diagnostics read.",
  刷新诊断: "Refresh diagnostics",
  检查项: "Checks",
  "覆盖运行时、模型、存储与行情数据源": "Covers runtime, model, storage and the market data source",
  展开逐项状态: "Expand per-check status",
  收起逐项状态: "Collapse per-check status",
  诊断失败: "Diagnostics failed",
  诊断状态: "Diagnostics status",
  "正在读取诊断摘要。": "Reading the diagnostics summary.",
  "加载中…": "Loading…",
  查看日志: "View logs",
  应用日志: "Application logs",
  "导出中…": "Exporting…",
  导出: "Export",
  "内容已脱敏。": "Contents are redacted.",
  导出诊断包: "Export diagnostics bundle",
  // --- 版本/迁移 ---
  数据架构与迁移: "Data schema & migration",
  数据架构: "Data schema",
  最近迁移: "Last migration",
  "正在读取数据架构…": "Reading the data schema…",
  版本信息: "Version info",
  "这次没读到版本：{detail}": "Could not read the version: {detail}",
  "这次没读到版本。": "Could not read the version.",
  // --- 许可 ---
  许可与责任边界: "License & responsibility",
  许可与第三方声明: "License & third-party notices",
  免责声明: "Disclaimer",
  // --- 关于 ---
  "关于 Prophex": "About Prophex",
  版本迭代说明: "Release notes",
  "历史版本（{count}）": "Version history ({count})",
  "正在读取版本…": "Reading the version…",
  当前版本: "Current version",
  当前: "Current",
  "这个版本还没有更新说明。": "This version has no release notes yet.",
  赞助: "Sponsor",
  "你的赞助，会让下一次迭代来得更快。": "Your sponsorship helps the next iteration ship sooner.",
  "赞助不影响任何功能，Apache-2.0 许可照旧。":
    "Sponsoring changes nothing functionally; the Apache-2.0 license stands.",
  "币安 Pay": "Binance Pay",
  "Binance App 扫一扫，站内转账。": "Scan with the Binance App for an in-app transfer.",
  "链上转账：USDT / ETH / BNB / BTC": "On-chain: USDT / ETH / BNB / BTC",
  "仅限 BNB Smart Chain (BEP20) 网络，转错网络无法退回。":
    "BNB Smart Chain (BEP20) only; transfers on a wrong network cannot be recovered.",
  微信: "WeChat",
  "微信扫码转账。": "Scan with WeChat to transfer.",
  "币安 Pay 收款码": "Binance Pay QR code",
  "BNB Smart Chain (BEP20) 收款码": "BNB Smart Chain (BEP20) QR code",
  微信收款码: "WeChat QR code",
  复制地址: "Copy address",
  已复制: "Copied",
  复制失败: "Copy failed",
  // --- 弹窗 ---
  关闭: "Close",
  系统说明: "System note",
  暂无日志: "No logs",
  "这里没有可显示的日志条目。也可能是这次没能读到日志文件——那种情况下，启动输出与诊断导出里会另有痕迹。":
    "There are no log entries to show here. It may also be that the log file could not be read this time — in that case the startup output and the diagnostics export carry traces of it.",
  "清除 DeepSeek API 密钥": "Clear the DeepSeek API key",
  恢复默认设置: "Restore default settings",
  取消: "Cancel",
  "处理中…": "Working…",
  确认继续: "Confirm",
  "这会删除已保存的 DeepSeek API 密钥，当前输入框中的草稿不会被保存。":
    "This deletes the saved DeepSeek API key; the draft in the input box is not saved.",
  "这会清除已保存的 DeepSeek API 密钥，并把模型配置、会话模型、接口地址、系统参数、超时与默认单笔风险恢复为默认值；界面语言保持当前语言不变；无法撤销。":
    "This clears the saved DeepSeek API key and restores model settings, the session model, the base URL, system parameters, timeouts and the default risk per trade to their defaults; the interface language stays as it is; this cannot be undone.",
  "{field}已修正到 {value}": "{field} corrected to {value}",
  "默认单笔风险已修正到 {value}%。": "The default risk per trade was corrected to {value}%.",
  "已恢复默认设置（界面语言不变）。": "Default settings restored (the interface language is unchanged).",
  // --- 思考等级（显式键：「关闭」两个字面量一形多义——弹窗关闭按钮走 zh 键 "关闭"） ---
  "thinking.off": "Off",
  "thinking.low": "Low",
  "thinking.high": "High",
  "thinking.max": "Max",
  // --- 模型面板 ---
  模型可用性: "Model availability",
  密钥已配置: "Key saved",
  密钥未配置: "No key saved",
  "{state} · 最近探测 {time}": "{state} · last probe {time}",
  "API 密钥": "API key",
  "已保存密钥，输入新值以替换": "Key saved — type a new value to replace it",
  "输入 DeepSeek API 密钥": "Enter the DeepSeek API key",
  接口地址: "Base URL",
  "DeepSeek API 密钥": "DeepSeek API key",
  "DeepSeek 接口地址": "DeepSeek base URL",
  分析模型: "Analysis model",
  "当前分析模型 {model} 未在 /models 返回，请重选；保存不会阻止，但分析启动会被阻止。":
    "The analysis model {model} is not in /models; re-select it. Saving still works, but starting an analysis will be blocked.",
  模型: "Model",
  思考等级: "Thinking level",
  分析模型思考等级: "Analysis model thinking level",
  "测试中…": "Testing…",
  测试连接: "Test connection",
  "刷新中…": "Refreshing…",
  刷新模型: "Refresh models",
  "清除中…": "Clearing…",
  清除密钥: "Clear key",
  // --- 会话模型 pane + 提示词编辑器 ---
  会话模型: "Session model",
  "当前会话模型 {model} 未在 /models 返回，请重选；保存不会阻止，但新建会话（使用此模型）或发送会被阻止。":
    "The session model {model} is not in /models; re-select it. Saving still works, but creating a session with this model or sending will be blocked.",
  会话模型思考等级: "Session model thinking level",
  "当前语言没有角色提示词可显示。": "No role prompts to show for the current language.",
  // --- 覆盖卡 ---
  还没有库文件: "No store file yet",
  "库文件 {size}": "Store file {size}",
  尚未下载: "Not downloaded yet",
  缺口无法判定: "Gaps cannot be determined",
  "缺 {count} 根": "{count} bars missing",
  "{span} · {missing}": "{span} · {missing}",
  "分析窗口 {requested} 根，实得 {available} 根": "Analysis window {requested} bars, {available} available",
  "上游始于 {date}": "Upstream starts {date}",
  已到上游最早: "Already at the earliest upstream bar",
  "{window}（{reach}）": "{window} ({reach})",
  "{count} 个周期尚未下载": "{count} timeframes not downloaded",
  "{count} 个周期无法判定": "{count} timeframes could not be determined",
  "{count}/{total} 有缺口": "{count}/{total} have gaps",
  "共 {count} 根": "{count} bars total",
  "{count} 个周期够不上分析窗口": "{count} timeframes cannot reach the analysis window",
  "{count} 个周期上游还有更早的": "{count} timeframes have older upstream data",
  "{count} 个周期上游确认无数据": "{count} timeframes confirmed empty upstream",
  "其中上游确认无数据 {count} 根": "{count} bars confirmed absent upstream",
  "{count}/{total} 账上完整": "{count}/{total} complete on record",
  "重探完成：{count}/{total} 个周期都问到了": "Re-probe done: {count}/{total} timeframes answered",
  "重探完成：问到 {answered}/{total} 个（{missed} 个没问到，可再试一次）":
    "Re-probe done: {answered}/{total} answered ({missed} did not; you can try again)",
  "{facts} · 网关没有给出任何周期。": "{facts} · the gateway reported no timeframes.",
  展开明细: "Expand details",
  收起明细: "Collapse details",
  上游还有更早的: "Older upstream data exists",
  账上完整: "Complete on record",
  上游起点: "Upstream start",
  "正在问上游 {done}/{total}": "Asking upstream {done}/{total}",
  重探上游起点: "Re-probe upstream start",
  "{count} 个周期尚未确认上游起点": "{count} timeframes have no confirmed upstream start",
  // --- 下载进度 ---
  下载进度: "Download progress",
  "已有一个下载在跑：本次没有开始新的下载，下面显示的是那个任务的进度。":
    "A download is already running: this request started nothing new; the progress below is that job's.",
  任务: "Job",
  "{job} · 开始于 {time}": "{job} · started {time}",
  完成段数: "Finished segments",
  本次取到: "Fetched this run",
  "{count} 根": "{count} bars",
  账上仍缺: "Still missing on record",
  当前段: "Current segment",
  "任务已结束。重新下载会从缺口继续。": "The job has finished. A new download continues from the gaps.",
  "取消已请求：正在取的那一批数据会取完，之后状态才会变成已取消。":
    "Cancel requested: the batch in flight finishes first, then the status turns to cancelled.",
  取消下载: "Cancel download",
  进度同步失败: "Progress sync failed",
  "同步中…": "Syncing…",
  重新同步: "Re-sync",
  "失败段（以下是上游原话）": "Failed segments (verbatim from upstream below)",
  失败段原因: "Failed segment reasons",
  // --- 行情数据浮层 ---
  "检查自选交易对在本机的覆盖与占用，并按交易对补下历史。":
    "Check local coverage and store usage per watchlist symbol, and backfill history per symbol.",
  本地覆盖: "Local coverage",
  "检查中…": "Checking…",
  检查: "Check",
  覆盖情况读取失败: "Could not read coverage",
  "覆盖情况读取失败（下方是上一次读到的结果）":
    "Could not read coverage (the results below are from the last successful read)",
  自选中还没有交易对: "No symbols in the watchlist yet",
  "先在侧栏把交易对加入自选，这里才会列出可检查的行情数据。":
    "Add symbols to the watchlist in the sidebar first; then this panel can list checkable market data.",
  下载深度: "Download depth",
  "启动中…": "Starting…",
  开始下载: "Start download",
  根数: "Bars",
  "请选择下载深度。": "Choose a download depth first.",
  "按每个周期各自往回取 {count} 根。": "Fetch {count} bars back per timeframe.",
  "请输入 {min}–{max} 之间的整数根数。": "Enter a whole number of bars between {min} and {max}.",
  "从最后一根已关盘 K 线往回取 1 年。": "Fetch 1 year back from the last closed candle.",
  "从最后一根已关盘 K 线往回取 3 年。": "Fetch 3 years back from the last closed candle.",
  "从最后一根已关盘 K 线往回取到上游最早。": "Fetch back from the last closed candle to the earliest upstream bar.",
  "将对上列 {symbols} 个交易对 × {timeframes} 个周期（共 {total} 段）下载所选深度。":
    "Downloads the chosen depth for {symbols} symbols × {timeframes} timeframes ({total} segments in total).",
  "覆盖情况出来后才知道要下载哪些交易对。":
    "Which symbols to download only becomes known once the coverage read finishes.",
  "这次没读到「有没有下载在跑」——如果确实有一个在跑，它仍在跑。":
    "This run could not read whether a download is running — if one is, it is still running.",
  正在确认行情数据覆盖情况: "Checking market data coverage",
  "正在读取本机行情库里各交易对的库文件占用与逐周期覆盖。":
    "Reading each watchlist symbol's store file usage and per-timeframe coverage from the local market store.",
  // --- 行情库存储区 ---
  行情库: "Market data store",
  存储: "Storage",
  刷新: "Refresh",
  存储读取失败: "Could not read storage",
  "存储读取失败（下方是上一次读到的结果）":
    "Could not read storage (the results below are from the last successful read)",
  正在读取行情库占用: "Reading market data store usage",
  "统计本机行情库文件与磁盘剩余空间。": "Measuring local market data store files and free disk space.",
  "行情库共 {total} · 磁盘剩余 {free}": "Market data store total {total} · free disk space {free}",
  无法读取: "Unavailable",
  "磁盘剩余低于 {threshold}": "Free disk space is below {threshold}",
  "下载仍可开始，但可能写满磁盘；可以先清理不再需要的行情库。":
    "Downloads can still start, but may fill the disk; clean up stores you no longer need first.",
  删除失败: "Delete failed",
  本机还没有行情库文件: "No market data store files on this machine yet",
  "查看或下载行情后，这里会列出每个交易对的占用。":
    "Once you view or download market data, each symbol's usage is listed here.",
  不在自选: "Not in watchlist",
  "删除 {symbol} 的行情库？此操作不可撤销；若当前正在查看它，图表会从上游重新取数。":
    "Delete the market data store for {symbol}? This cannot be undone; if you are viewing it now, the chart will refetch from upstream.",
  "1 年": "1 year",
  "3 年": "3 years",
  全部: "All history",
  自定义根数: "Custom bars",
  等待中: "Waiting",
  下载中: "Downloading",
  已完成: "Completed",
  免责声明说明: "About the disclaimer",
  用途边界: "Scope",
  "系统仅提供研究辅助与结构化分析，不构成投资建议。":
    "The system only provides research assistance and structured analysis; it is not investment advice.",
  执行责任: "Execution responsibility",
  "开平仓、仓位和杠杆决策须由你自行确认并承担结果。":
    "Entry/exit, sizing and leverage decisions are yours to confirm and own.",
  风险认知: "Risk awareness",
  "极端波动、流动性变化和接口异常可能让结论快速失效。":
    "Extreme volatility, liquidity shifts and API faults can invalidate conclusions quickly.",
  数据发送说明: "About data sent",
  发送内容: "What is sent",
  "当前分析所需的市场快照、技术事实、历史引用、仓位参数与角色提示词。":
    "The market snapshot, technical facts, historical references, position parameters and role prompts this analysis needs.",
  不发送内容: "What is not sent",
  "本地日志、SQLite 数据库原始文件和未被纳入当前分析的其他页面内容。":
    "Local logs, the raw SQLite database file, and content from other pages not part of this analysis.",
  调用目的: "Purpose",
  "仅用于生成当前分析链所需的严格 JSON 结构化输出。":
    "Only to produce the strict JSON structured output this analysis chain needs.",
  密钥存储说明: "About key storage",
  保存方式: "How it is stored",
  "DeepSeek API Key 仅保存在本地 Gateway 设置中，设置页不会回显原值。":
    "The DeepSeek API key is stored only in local gateway settings; the settings page never echoes it.",
  清除动作: "What clearing does",
  "清除密钥后模型状态回到待配置，后续分析无法启动。":
    'After clearing the key, model status returns to "not configured" and analyses cannot start.',
  项目许可: "Project license",
  "Apache-2.0；完整文本见下方。": "Apache-2.0; the full text is below.",
  第三方组件: "Third-party components",
  "下列为本机实际使用的第三方组件与许可名。":
    "The third-party components actually used on this machine, with their license names.",
  "Python 运行时": "Python runtime",
  "Web 框架": "Web framework",
  数据与模型: "Data & models",
  网络: "Networking",
  加密: "Cryptography",
  前端运行时: "Frontend runtime",
  UI: "UI",
  画布: "Charting",
  样式: "Styling",
  图标: "Icons",
  随包运行时: "Bundled runtime",
  解释器: "Interpreter",
  原生库: "Native libraries",
  系统运行库: "System runtime",
  许可例外: "License exceptions",
  双许可: "Dual license",
  "许可全文（项目 Apache-2.0 + 例外）": "Full license texts (project Apache-2.0 + exceptions)",
  其余组件: "Other components",
  "Microsoft VC runtime（微软专有再分发条款，不是开源许可）":
    "Microsoft VC runtime (Microsoft's proprietary redistribution terms, not an open-source license)",
  "OpenSSL 3.5.5（Apache-2.0）· libffi（MIT）· expat（MIT）· zlib（zlib 许可）· Tcl/Tk 8.6（BSD 风格）· SQLite 3.50.4（公有领域）":
    "OpenSSL 3.5.5 (Apache-2.0) · libffi (MIT) · expat (MIT) · zlib (zlib license) · Tcl/Tk 8.6 (BSD-style) · SQLite 3.50.4 (public domain)",
  "CPython 3.12.13（PSF-2.0）· pip 25.0.1（MIT）": "CPython 3.12.13 (PSF-2.0) · pip 25.0.1 (MIT)",
  "React / React DOM 19（MIT）· @radix-ui/react-dialog / react-select（MIT）":
    "React / React DOM 19 (MIT) · @radix-ui/react-dialog / react-select (MIT)",
  "KLineCharts 10（Apache-2.0，带 NOTICE）": "KLineCharts 10 (Apache-2.0, with NOTICE)",
  "class-variance-authority（Apache-2.0）· clsx（MIT）· tailwind-merge（MIT）":
    "class-variance-authority (Apache-2.0) · clsx (MIT) · tailwind-merge (MIT)",
  "lucide-react（ISC）": "lucide-react (ISC)",
  "FastAPI（MIT）· Starlette（BSD-3-Clause）· Uvicorn（BSD-3-Clause）":
    "FastAPI (MIT) · Starlette (BSD-3-Clause) · Uvicorn (BSD-3-Clause)",
  "Pydantic / pydantic-core（MIT）": "Pydantic / pydantic-core (MIT)",
  "httpx / httpcore（BSD-3-Clause）· h11（MIT）· websockets（BSD-3-Clause）":
    "httpx / httpcore (BSD-3-Clause) · h11 (MIT) · websockets (BSD-3-Clause)",
  "cryptography（Apache-2.0 OR BSD-3-Clause）": "cryptography (Apache-2.0 OR BSD-3-Clause)",
  "certifi、pathspec": "certifi, pathspec",
  "typing_extensions、CPython": "typing_extensions, CPython",
  "cryptography（Apache-2.0 OR BSD-3-Clause）· packaging（Apache-2.0 OR BSD-2-Clause）":
    "cryptography (Apache-2.0 OR BSD-3-Clause) · packaging (Apache-2.0 OR BSD-2-Clause)",
  // --- about-content ---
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
  已连接: "Connected",
  连接失败: "Connection failed",
  待配置: "Not configured",
  状态未知: "Status unknown",
  "{list}。": "{list}.",
};
