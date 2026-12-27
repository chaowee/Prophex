# AGENTS.md — Prophex 协作规约

本仓工作的**唯一操作规约来源**，同时约束人类贡献者与 AI 助手；贡献流程见 `CONTRIBUTING.md`。产品是本地优先的主观交易工作站，文档保持简洁的“当前状态”形态。

## 0. 项目与运行

React 19 + KLineCharts 画布（`apps/web`）+ 本地 FastAPI/SQLite 网关（`apps/gateway`）+ Tauri v2 Windows 便携桌面壳（`apps/desktop`）。单人使用、本机运行、Windows x64。

- 最终用户运行形态：免安装便携版 `Prophex.exe`（由 GitHub Actions `.github/workflows/release-portable.yml` 云端编译打包，产物输出到仓根 `release/` 且 `.gitignore` 忽略），点击关闭默认隐藏到托盘维持触价提醒，数据目录在同级 `data/`
- 源码开发启动：`pnpm gateway:dev`（18432）+ `pnpm dev`（5174，独立 HMR 入口）
- 便携运行时校验：`pnpm desktop:smoke`（无源码隔离验证便携 Python 运行时与前端产物）；桌面图标生成：`pnpm desktop:icons`
- 开发态状态目录：`.runtime/local-state/`（业务库、行情库、令牌、密钥、日志）

## 1. 硬约束（违反即事故）

| 约束 | 说明 |
|---|---|
| 没有自动备份 | 回滚只靠用户手动复制的外部副本。**删除/移动任何文件前必须先向用户说明并确认** |
| 改代码只用编辑工具 | 不用 shell 字符串替换改代码；批量迁移必须是一次性脚本 + 迁移后全量门禁 |
| 不信退出码 | 门禁结论必须从日志里逐段读，不只看退出码 |
| 两处语义锁定 | `_cache_expired()` 的流短路、`readiness_detail("live")` 的精确返回值——由测试断言锁定 |
| 不改门禁预算与顺序 | 行数/写死色预算与 15 段顺序由 `scripts/gates/gate-contract.node-test.mjs` 钉住；改动必须同步改该测试 |
| 新颜色只能用令牌 | 先加 `apps/web/src/ui/tokens/design-tokens.json`，再跑 `pnpm --filter web tokens:generate`；写死色预算由 `gate:contract` 钉住 |
| 不编造元数据 | 许可证为 Apache-2.0；`authors` / `urls` 没有真值就不填 |
| 不擅删死代码 | 发现死代码照实报告；只有用户要求时才动 |
| 不写决策编号 | 代码注释与文档中不得出现“字母-数字”式内部编号；只写理由本身 |
| 不写修改痕迹 | 文档与注释只描述当前版本，不写“此前/曾/已改为/修订记录/更新日志” |
| 版本页同步 | 凡用户可见的新增功能、体验优化或问题修复，收尾前必须检查并同步当前版本在 `apps/web/src/ui/pages/settings/about-content.ts` 与 `apps/web/src/ui/lib/i18n/en-copy/settings-about.ts` 的迭代说明；版本号与双语完整度由门禁强校验，GitHub Release 正文由 `scripts/runtime/release-notes.mjs` 单源渲染 |
| 代码洁癖、长期主义 | 所有行为都按终极方案执行，不做过程补丁、修根因、不留死代码/兼容垫片/待办标记；绕门禁指令只减不增。细则见 §5.5 |

## 2. 状态诚实性（核心设计原则）

- **状态不撒谎**：没有结论就说“未知”。行情可用性是三态 `boolean | null`，`null` 时说「正在确认行情源」，不说「正在加载 K 线」。
- **占位值不冒充结论**：`"待配置"` 不等于“已探测且失败”；“正在同步”不等于“同步完成”。
- **死声明要删**：空操作函数、从不生效的持久化、恒真断言、指向未生成令牌的 `var()`——发现即报告，用户同意即删。
- **布局不编码原因**：故障态只有一种形态，原因交给文案。
- **界面不许承诺它做不到的事**：按钮永远可点却点了没反应、提示写着某个键但那个键不存在，都算撒谎。

## 3. 质量门禁：15 段（`pnpm check`）

顺序被 `gate:contract` 断言，不得改动顺序或增删段。

| # | 段 | 通过时应当看到 |
|---|---|---|
| 1 | `security:exceptions` | 无输出即通过（校验例外台账，不是 CVE 扫描） |
| 2 | `maintainability` | `Maintainability check passed.` |
| 3 | `dependencies:consistency` | 无输出即通过（依赖声明 + 11 处版本一致，含关于页版本说明） |
| 4 | `gate:contract` | `fail 0`（`pass N` 会随断言增加，别把 N 当契约） |
| 5 | `gateway:lint` | `All checks passed!` |
| 6 | `gateway:typecheck` | `Success: no issues found in N source files` |
| 7 | `gateway:test` | `N passed, M deselected`（M = `@pytest.mark.live` 用例数） |
| 8 | web `typecheck` | 无输出即通过 |
| 9 | web `lint` | `0 errors`、`0 warnings` |
| 10 | web `test` | `Test Files N passed` 与 `Tests N passed` |
| 11 | web `build` | `✓ built in Xs`；写死色预算印在 `prebuild` |
| 12 | `check:typography` | `Typography check passed.` |
| 13 | `styles:test` | `fail 0` |
| 14 | `format:check` | `All matched files use Prettier code style!` |
| 15 | `gateway:format:check` | `N files already formatted` |

链外：`pnpm --filter web test:settings`（动设置页时单独跑，跑整个 `ui/pages/settings/**` 并带类型检查）；`pnpm desktop:smoke`（隔离验证便携运行时与前端产物启动）。

门禁里的第 11 段 `web build` 始终完整执行 `tsc -b`、样式检查与 Vite 构建，并在打包结束后校验行情流路径存活。

## 4. 仓库布局

```text
apps/desktop             Tauri v2 桌面壳（启动过渡页、无边框窗口、单实例、系统托盘、原生触价提醒、原生 PDF 导出、便携目录管理）
apps/web                 React 应用（含 src/generated/ 自动生成契约）
apps/gateway             FastAPI 网关
  src/prophex_gateway/
    contracts/           跨端共享业务常量真源（shared_constants.json）
    services/
      alerts/            本机画布与方案触价提醒（SQLite 持久化、后台流订阅与离线越界核查）
      analysis/          编排、persona、确定性评估、客观事实
      macro/             独立宏观与期权只读缓存、跨资产相关性与宏观体制分类
      market/            行情服务、流、下载、情绪、品种目录
      market_store/      按交易对分文件的行情库（LRU 连接池 + 按标的写锁）
      report/            报告装配、空间价位尺、事后回放核验、溯源、数值审计
      recognition/       基于本地已收盘 K 线的传统图表结构、形态、谐波、背离与价格带共振识别
      research/          战略研究态势舱、战略研报、角色隔离战略基线与外部 AI 事实快照桥
      research_facts/    长周期筹码、时段主动流、历史条件样本基率、内存全市场广度与持仓模拟
      task/              任务生命周期与状态
      chart/             画布对象、语义、读数
      technical/         技术指标与信号
      trading/           仓位与自选
      system/            系统就绪聚合与诊断包导出
      infra/             存储、归档编号计数、加密、日志、provider、代理解析、协议
      chat/              会话、工具、流、投影
      deterministic/     确定性分析内核
      evidence/          提示词共享输入与证据载荷构造
      geometry_readout/  几何读数（箱体/扇形/线/形态）
      prompt_builder/    提示词构造
      settings/          应用设置校验与读写
scripts/
  contracts/             OpenAPI + 共享常量前端契约生成（contracts:generate）
  gates/                 15 段门禁与契约测试
  runtime/               受管运行时、bundle 获取、便携版打包与图标生成、清理、wheelhouse
  licenses/              npm / Python / Rust 许可扫描
vendor/                  运行时落点（仅 README 入库；内容由 runtime:fetch 下载）
notices/                 第三方许可全文
```

运行时依赖不入库：`vendor/` 只保留说明，Python 与 wheelhouse 由 `scripts/runtime/runtime-bundle.json` 固定，并由 `pnpm runtime:fetch` 下载。升级运行时必须发布新 bundle 并更新清单，不能只改本地 `vendor/`。`pnpm runtime:pack` 只负责生成 bundle，上传与清单更新是发布步骤。

## 5. 后端边界

- `api/routers/` 只做 HTTP：解析请求、调用服务、翻译错误；不得访问 `runtime.storage`，不得 import 服务私有符号。
- `services/` 不依赖 `HTTPException`，不用 `TYPE_CHECKING` 绕过依赖方向，不用 mixin、文件级 `noqa`、动态 `__getattr__`。
- `services/*` 包级依赖保持严格单向无环（DAG），由 `scripts/gates/check-maintainability.mjs` 静态校验；跨服务类型走 `services/infra/protocols.py`。
- 跨端契约与业务常量统一由后端 OpenAPI 与 `contracts/shared_constants.json` 经 `pnpm run contracts:generate` 生成至 `apps/web/src/generated/`，由 `gate:contract` 强校验零漂移。
- 行数预算：生产代码 Python 750、TS/TSX 500、CSS 600、MJS 500、Rust 650（测试文件与测试脚手架豁免单文件行上限）；生产文件超预算先拆职责，不调预算。
- 日志：结构化字段进 `LogService`；例行重试/探针用 DEBUG，可行动失败用 WARNING/ERROR；不吞异常。
- 时间：需要可注入时钟的地方用显式接缝（如 `store.now`），不直接在业务逻辑里散落 `datetime.now()`。
- 数据库：业务库与行情库分离；写入先落数据再记账；迁移只追加。

## 5.5 代码洁癖（硬约束）

- **修根因，不叠补丁**：同一处第二次修补必须重构；不在旧分支上再加开关、再加一层判断。
- **死代码直接删**：未使用的函数/类型/导出/参数/配置、注释掉的代码；发现即报告并在当轮处理。
- **不留兼容垫片**：不写 re-export 别名、双路径、`_unused` 改名保留；直接改调用点。
- **不留待办与调试残留**：待办标记、`debugger`、`breakpoint`、临时 `print` 一律不允许；调试用日志。
- **一个事实一份声明**：同一规则/词表/默认值只写一处；跨端词表由 `gate:contract` 对账。
- **不过早抽象**：三行重复优于错误抽象；第二次真实复用时才抽。
- **不写空壳防御**：空 catch、静默 fallback、永远不可达的分支直接删；错误要么处理要么抛出。
- **不绕门禁**：`type: ignore`、`@ts-ignore`、`eslint-disable`、`noqa` 只能减少不能增加；新增必须附理由并同步下调预算（预算只降不升）。
- **到预算前拆分**：不写巨型函数/hook/类；新增模块先放对域包。
- **依赖单向、无环**：不通过 `TYPE_CHECKING`、mixin、`__getattr__` 绕过依赖方向。
- **命名与注释说当前事实与理由**：不写“改了什么”。

以上待办标记、调试残留与绕门禁预算由 `scripts/gates/gate-contract-cleanliness.node-test.mjs` 机械检查。

## 6. 前端设计约定

- 设计令牌真源是 `apps/web/src/ui/tokens/design-tokens.json`；颜色/圆角/阴影/间距不写死。
- **选中按承载分两族**：
  - 行/卡族：透明底 + 墨色叠加、无边框（hover `--ink-hover`、选中 `--ink-active`）。
  - 胶囊族：黑底白字（`Button variant="solid"`）；周期药丸、指标触发器、隐藏图层、线型、批量选择都属这一族，形状统一 `Button size="dense"`。工具轨复用同一组黑底白字选中令牌，但保持 24×24、6px 圆角的方形工具钮（工具轨例外）。
  - 选中项与滑块允许 1px 影；流内容器不带影。
  - 深色/黑底控件的键盘焦点使用内侧白环，不得使用与背景同色的黑轮廓。
  - 轻量浮层关闭播 `linger` 退场；通知横幅无论成功/失败都可手动关闭。
- 图表上方每一行是固定高度：新控件只能进浮层或就地替换。
- 插入点必须在被操作者之外：新内容不得把用户正要点的那一项推走。
- 同族工具必须同形；可展开必画指示符（`<summary>` 加 `display:flex` 会失去三角）。
- 可访问名不许被兜底 `aria-label` 覆盖：兜底名只属于没有可见文字的按钮，有可见文字的按钮必须念出自己的文字；显式 `aria-label` 的覆盖语义是已决豁免，不得用作兜底。
- 说明文案不重复标题：只写标题没有的后果、边界、默认值、例外、范围。

## 7. 文档策略（洁癖，硬约束）

产品文档只服务用户与当前维护者，不携带工程考古。

**项目文档（6 份）**

1. `README.md`（根）：用户文档的中文默认版——是什么、怎么装、怎么用、数据与备份、排障、分发。
2. `README.en.md`（根）：同一份用户文档的英文对等版；改 `README.md` 时必须同步改它。
3. `AGENTS.md`（根）：本文件，开发与协作规约。
4. `apps/gateway/README.md`：网关边界、数据布局、模块地图。
5. `apps/web/README.md`：前端页面结构、状态归属、客户端边界。
6. `apps/gateway/tests/samples/README.md`：重放样本格式与录制方式。

除上述 6 份外，不新增产品文档。

**社区规范文件（GitHub 约定，不属于项目文档）**

- `CONTRIBUTING.md`：贡献流程、开发环境与提交前验证。
- `CODE_OF_CONDUCT.md`：Issue、PR、Discussions 与代码评论的行为准则。
- `SECURITY.md`：漏洞私下报告方式、支持范围与不在范围内的类型。
- `.github/ISSUE_TEMPLATE/`：Bug 与功能建议表单，以及 Discussions / Security 分流入口。
- `.github/PULL_REQUEST_TEMPLATE.md`：PR 变更说明、验证清单与 AI 辅助披露。

这些文件只写当前流程与边界，不写变更历史、内部决策编号或工程考古。

**法务三件（不属于项目文档，分发必须随附）**：`LICENSE`、`THIRD_PARTY_NOTICES.md`、`notices/`。许可正文逐字保留，不改写。

**写作规则**

- 只写当前版本的事实与理由；不写变更历史、修订记录、日期、CHANGELOG。
- 不出现内部决策编号；注释与文档里只保留“为什么这样做”。
- 不引用不存在的文档路径（不设决策台账、wiki 或 plans 目录）。
- 版本内钉死：每个发布标签对应一份文档快照；改行为的那次提交必须同步改对应文档。
- 文档不重复代码已经说清的事；用户文档不写内部模块名，开发文档不写用户教程。

## 8. 测试与验证

- 新增行为先想“哪条断言会红在错误的方向”；测试名描述规则，不描述实现步骤。
- 稳定优先：时间、随机、并发相关的断言必须注入固定时钟或固定序列。
- 测试替身与真实类签名保持一致；不 mock 被测对象自己。
- 每次改动至少跑对应域测试；跨端契约、预算、依赖方向改动跑 `pnpm check`。
