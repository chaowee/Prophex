# Prophex Gateway

Gateway 是唯一的业务运行时（FastAPI + Python + SQLite，Windows x64）：接收 Web UI 与本地控制面的请求，代理 Binance 行情与 DeepSeek 推理，业务对象只落在这里。

## 负责什么

- 接收请求，并以结构化日志、诊断摘要与发现记录回答状态询问
- 用 SQLite 持久化设置、报告、任务、画布对象、本机触价提醒、自选、界面偏好与迁移状态
- 拉取行情快照、计算技术事实、估算仓位；按交易对维护本地行情库（K 线、覆盖台账、衍生品时间序列与快照、显式下载与后台预热）
- 编排分析任务（无依赖阶段波次并发推理、主线程顺序落账）、任务事件流（seq 轮询续传）与报告落库；装配四章战术备忘录、三态执行与观察预案裁决、纵向空间价位尺及事后确定性 K 线回放核验

## 单跑方式

```powershell
pnpm gateway:dev   # 拉起网关（Python 环境由受管运行时准备）
```

便携桌面版运行方式见根 [`README.md`](../../README.md)；构建、测试与质检命令见 [`AGENTS.md`](../../AGENTS.md) §3。

## Web UI 托管

便携桌面宿主（`apps/desktop/src-tauri`）启动网关时设置 `PROPHEX_SERVE_WEB=1`、`PROPHEX_WEB_DIST=<app/web>` 与 `PROPHEX_DESKTOP_HOST=1`，由 `web_static.py` 同源提供 `/`、`/assets/*` 与根静态文件，在 `index.html` 中注入 `window.__PROPHEX_CONFIG__`（本地 token、日志级别、当前 `system.language`），并在 CSP `connect-src` 中放行 WebView2 本地 IPC。桌面身份只由 Rust 注入的 `window.__PROPHEX_DESKTOP__` 表达，网关环境变量只用于服务端 CSP。界面与 API 因此共用一个端口，不需要 `vite preview`、CORS 或第二份 token 配置。

`pnpm gateway:dev` 默认不托管界面（`PROPHEX_SERVE_WEB` 未设置），供 `pnpm dev` 的 5174 代理使用。`serve.py` 直接把 app 对象交给 uvicorn，不依赖 import 字符串，适配便携打包形态。

## 边界与安全模型

- **单进程**（`serve.py` 不向 uvicorn 传 `workers`）：进程内限流、SQLite 连接管理、内存事件总线与上游 WebSocket 都以此为前提。
- **回环主机与响应隔离**：`LoopbackHostMiddleware` 强制校验 HTTP/WebSocket `Host` 为本机回环地址，阻断 DNS 重绑定；托管 `index.html` 时按请求生成随机 `nonce`，附带 `Content-Security-Policy`、`X-Frame-Options: DENY` 与 `Cache-Control: no-store`。
- REST 除 `/health` 外全部要求 `X-Prophex-Token`；WebSocket 的 token 只在 `Sec-WebSocket-Protocol` 传输，不进入 URL 或日志。行情流与浏览器提醒通道同时校验回环 `Host` 与受控 `Origin`；不带 `Origin` 的桌面壳提醒通道只凭令牌直连。
- 搜索/抓取工具对目标 URL 实施全局公网 IP 与 DNS 解析重绑定校验，拦截回环、私网、链路本地与 CGNAT 地址。
- 业务库（设置 / 报告 / 任务 / 画布对象 / 界面偏好）与行情库（按交易对一个 `<symbol>.db`，LRU 连接复用、只读查询走 `mode=ro`、按标的细粒度写锁）分离，互不写入；`/ws/market` 与会话 SSE 流均采用原生 `asyncio` 队列唤醒。
- 任务单运行 + 单排队，同一波次内无数据依赖的角色并发推理并在主线程按序落账，取消请求即时中断在途推理流并释放运行槽；所有 persona 使用同一个 DeepSeek 模型并强制 JSON 输出。
- 报告落库使用内部 envelope，对外只暴露最小记录集合。

## 上游连接与代理

- 所有上游客户端（Binance REST/WebSocket、DeepSeek 推理、Chat 流、Search/Fetch）共用一份系统代理解析：环境变量优先，其次 Windows 系统代理。没有应用内代理设置。
- 系统代理是外部事实，`ProxyRuntime` 对它**即查即读**（注册表/环境读取是微秒级的）：出口变了就换一代。`HttpClientPool` 按代际持有 `httpx.Client`，借出前发现代际变了就自动重建；行情流也在每一拍比对代际、自己退场重建——先起网关后开代理，行情与模型在一个重试周期内自愈，不需要重启或手动重连。在飞请求等自己释放后才关闭旧连接。
- 冷却只由上游限流（418/429）触发，记在**发生错误的那次请求实际使用的出口**上：出口指纹变了冷却自动失效。同一出口仍处于限流冷却时，重连与刷新返回当前等待时间，不假装恢复；瞬时失败（超时/网络错误）不记账——重试的节拍属于后台刷新线与显式重连。
- `POST /api/v1/network/reconnect` 的职责是"马上生效"：立刻强刷一次代理解析（无条件换代）、清除宏观源地区受限冷却、让行情流断开重连、重新取证并探测模型连通，不等下一个自然节拍。行情取证是单飞的：并发调用共享同一次在途尝试；快照端点单次尝试，用户自己就是重试。
- 已知边界：TUN 模式的代理不改系统代理注册表，出口指纹恒为 direct——TUN 隧道起来后行情按既有节拍（刷新线 30 秒）自愈；仅"直连时已被 418/429 封禁"这一罕见组合需要等冷却自然过期。
- 行情流除上游断开外，还有静默 watchdog：连接在但超过门槛没有帧即断开重连。用户重连与代理代际变化也会让旧 socket 主动退场。
- 模型连通性同样有**服务端节拍**（30 秒一轮零 token 的 GET /models），不依赖前端开着：断网后 `runtime_status` 会自己走完 connected → failed，而不是等下一次人为探测；同一调用配置下若推理级探测已确认失败（如余额不足或拒绝访问），目录节拍成功不会覆盖该失败结论。探测回写只在状态/清单/错误码变化时落库，节拍不带来写放大。`encryption.key` 同理按外部事实对待——加解密**每次操作现读**，运行期换掉 key 文件后下一次持久化就用新钥。

## 进程生命周期

- 便携桌面宿主（`apps/desktop/src-tauri`）以无控制台子进程拉起 `prophex_gateway.serve`，并绑定 Windows Job Object（`KILL_ON_JOB_CLOSE`）确保宿主异常退出时不遗留孤儿网关；单实例互斥由桌面壳与 `gateway.lock` 双层兜底。
- 托盘「退出 Prophex」先通过带令牌的 `POST /api/v1/system/shutdown` 触发完整 lifespan 收口（刷写 SQLite WAL、回收后台刷新线与会话线程），超时后才回退强杀子进程。
- 网关持有 `gateway.lock`（state 目录内）：同一事实库同时只允许一个网关写库，桌面宿主与 `pnpm gateway:dev` 共库时由它互斥——第二个进程启动即被拒绝并说明原因。崩溃残留的锁由"持锁者已死即接管"消化。
- 桌面宿主启动阶段若健康检查超时或失败，会先回收本次拉起的子进程再向启动页展示错误诊断与日志入口，不留下无人认领的网关。

## 行情库：数据与台账

每个交易对一个 `market-data/<SYMBOL>.db`，装 K 线、覆盖台账与衍生品序列。台账是**缓存**：

- `coverage` 的 `covered_from/covered_to/holes` 记录"本地缺什么"；只有真实写入 K 线的路径能改它。
- 图表声明、读路径补数、分析窗口的完整性都从**本屏实际 K 线**派生（`observed_coverage`），不直接抄台账的洞；台账与数据不一致时数据胜出，并记一条 `Coverage ledger drift` 警告。
- `coverage_upstream_empty` 是**另一条事实**：上游已核实没有 K 线的区间。它不销本地洞；声明按它给出 `upstream_empty` 理由。
- 空页要复核一次（同段两次空页）才记录上游空段；近期尾窗不记。确认请求计入页预算。

存量台账与 K 线不一致时用一次性对账命令修正（会写 `coverage`，不动 K 线；便携版可传 `--state-dir <data 路径>`）：

```powershell
# 先彻底退出 Prophex（托盘菜单 → 退出 Prophex）或停掉 pnpm gateway:dev
# 手动复制状态目录到外部备份（没有自动备份）
pnpm market:reconcile            # dry-run：只读，打印差异
pnpm market:reconcile --apply    # 写回从 K 线反推的 covered/holes
pnpm check
```

## 数据布局

便携版位于 `Prophex.exe` 同级 `data/`；源码开发模式默认 `.runtime/local-state/`：

| 内容 | 位置 |
|---|---|
| 业务库 | `prophex.db` |
| 宏观与期权缓存库（FRED / Yahoo Finance / Stooq 冷备 / Deribit 公开只读缓存） | `macro-data.db` |
| 外部 SOTA 免密钥确定性战略事实快照 | `research-context/` |
| 行情库（K 线、覆盖台账/空段事实、衍生品历史/快照） | `market-data/<SYMBOL>.db` |
| 聊天附件 | `chat-attachments/` |
| 本机令牌 / 加密密钥 | `.token` / `encryption.key` |
| 桌面壳最近一次读取的界面语言缓存 | `desktop-language.txt` |
| 结构化日志 | `gateway.log`、`gateway-stdout.log` |

## 模块地图

`src/prophex_gateway/services/` 按域分包并维持单向无环依赖（DAG）：

- `alerts/`：本机触价提醒持久化仓储（`alert_repository`）、状态缓存与评估器（`alert_state_cache`、`alert_evaluator`）、画布图层联动（`alert_asset_sync`）、独立提醒事件通道（`alert_event_channel`）与行情流消费者适配（`market_stream_consumer`）
- `analysis/`：多角色波次编排、角色隔离战略基线注入、persona 执行与主线程提交（`orchestrator_persona_commit`）、三态方案裁决选型（`plan_selection`）、确定性识别结构注入（`recognition_context`）、确定性评估、客观事实
- `macro/`：独立 `macro-data.db` 宏观（含 FRED 美联储净流动性 `WALCL - WTREGEN - RRPONTSYD` 与 `T10Y2Y` 利差）、Yahoo Finance 双主机跨资产同步（附 FRED 核心美股与 Stooq CSV 尽力冷备）与 Deribit 期权墙公共接口同步、按源冷却与地区受限隔离（451/403/429）、跨资产相关性迁移与宏观体制分类（`macro_service`）
- `market/`：行情服务、同出口限流预算与前后台节拍调度（`request_budget`）、流与双通道静默看门狗（`stream_health`）及客户端队列合并（`stream_client_queue`）、显式下载与 `15m/30m/1h` Binance Vision 月度静态归档预取加速（`binance_vision_archive`）、情绪增量采集与自选预热、同窗免 451 镜像优先现货订单流对照（`spot_perp_flow`）、品种目录
- `market_store/`：按交易对分文件的行情库（K 线、覆盖台账、已核实空段、衍生品网格序列与快照；LRU 连接池、只读连接与按标的写锁）。`observed_coverage` 从实际 K 线派生缺口/理由，`window_coverage` 提供窗口完整性读数，`coverage_facts` 是台账/空段事实的读写；一次性对账 CLI 位于网关顶层 `market_reconcile_cli.py`（`reconcile.py` 只保留对账逻辑）
- `report/`：四章战术报告装配、按日单调归档编号（`PX-TA`）、纵向空间价位尺聚合（`price_ladder`）、输入溯源、选定方案事后 K 线回放核验（`report_outcome_service`）、用户主观执行决定印章读时水合、数值与资产标识脱敏审计、按语言生成的确定性文案
- `recognition/`：基于本地已收盘 K 线的确定性趋势线与通道、水平支阻与斐波那契、突出筹码峰、70% 价值区与高量带、波段极值锚定 VWAP 回测、经典反转与收敛形态、8 族标准谐波（含投影反转区）、BOLL/KC 波动率挤压带、常规与顺势隐性背离、关键位门控 K 线信号与跨维价格带共振（`recognition_service`）
- `research/`：战略研究态势舱（免模型脉搏、大周期坐标与异动推荐课题）、全维战略大盘研报与专项编排、按日单调归档编号（`PX-SR`）、与战术报告同构的行内语义强调预算执法、战略基线卡机械失效护栏评估，以及外部 SOTA 双向事实快照与校验导入桥（`research_service`、`strategic_anchor_service`、`cockpit_service`、`context_bridge`；配套便携命令行 `research_cli.py`）
- `research_facts/`：长周期筹码分布（POC/VAH/VAL/LVN）、亚欧美 UTC 时段主动流、历史条件样本基率（含覆盖天数与样本门槛）、内存瞬时全市场广度漏斗（零落盘）、纯数学持仓动作模拟器与个人历史报告复盘聚合（`research_facts_service`）
- `task/`：任务生命周期、状态机、取消信号与单写线程快照落盘（`task_persistence`、`task_lifecycle`、`task_queue`、`task_runtime`）
- `evidence/`：提示词共享输入与市场事实/技术附录载荷构造（纯函数，不读库）
- `chart/`：画布对象、语义、读数
- `technical/`：客观价格结构底座、统一 35 项参数化技术指标算子与结构化读数、常规背离与信号事件
- `trading/`：仓位计算与自选管理
- `system/`：系统就绪探针聚合（`readiness_service`）与诊断包导出（`diagnostics_export_service`）
- `infra/`：SQLite 存储引擎与分域仓储辅助（`storage_engine`、`storage_*_repository`、`storage_reports`、`storage_chat`、`storage_tasks`、`storage_research`）、显式时钟（`clock`）、并发与受控后台原语（`single_flight`、`single_flight_job_registry`、`background_slot`、`cancellable_pool`、`periodic_worker`）、原子写盘（`atomic_io`）、按日单调归档编号分配器（`document_serial`）、AES-GCM 加密（`encryption`）、结构化持久流日志、共享 LLM 客户端与协议（`provider_client`、`provider_protocol`、`provider_persona_stream`、`llm_json`、`llm_retry`、`http_security`、`upstream_errors`）、量级自适应数值与区间解析（`number_format`、`price_range_parser`）、代理解析（`proxy`）、client 代际池（`http_client_pool`）、跨服务协议
- `chat/`：会话、只读本地数据/复盘核验/持仓演练/战略研究与交易辅助工具（`tool_trading`、`tool_research`）、联网工具、原生异步 SSE 流、有界 LRU 增量事件投影与上下文压缩
- `deterministic/`：确定性分析内核、先验参考箱体（`prior_box`）与手绘画布关键位候选方案（`canvas_plans`）
- `geometry_readout/`：几何读数（箱体 / 扇形 / 线与锚定 VWAP / 形态）
- `prompt_builder/`：提示词构造与输出归一化
- `settings/`：应用设置校验与读写

## 接口面

端点、请求 / 响应信封、限流与错误码以 `src/prophex_gateway/api/routers/`、`src/prophex_gateway/models/` 与 `src/prophex_gateway/contracts/shared_constants.json` 为唯一真源；前端契约经 `pnpm run contracts:generate` 自动生成并由 `gate:contract` 校验同步。

## 测试

```powershell
pnpm gateway:test        # 离线用例（live 用例按标记跳过）
pnpm gateway:test:live   # 需要真实 Binance 连通
pnpm gateway:lint
pnpm gateway:typecheck
```
