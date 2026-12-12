import type { SettingsSectionId } from "@/ui/lib/settings-sections";

export type GuideNodeId =
  | "cockpit"
  | "research_memo"
  | "strategic_anchor"
  | "canvas_recognition"
  | "analysis"
  | "tactical_report"
  | "chat_alerts";

export type GuideScenarioId = "all" | "macro_first" | "trade_plan" | "manage_review" | "zero_token";

export type GuideRailKind = "strategic" | "tactical";

export type GuideHealthAxis = "market" | "model" | "none";

export type GuideNavTarget =
  | { kind: "mode"; mode: "workspace" | "research"; label: string }
  | { kind: "section"; section: SettingsSectionId; label: string };

export interface GuideNodeDef {
  id: GuideNodeId;
  rail: GuideRailKind;
  col: 1 | 2 | 3 | 4;
  title: string;
  subtitle: string;
  costTag: "0-Token" | "AI" | "0-Token / AI";
  healthAxis: GuideHealthAxis;
  summary: string;
  steps: readonly string[];
  boundaries: ReadonlyArray<{ q: string; a: string }>;
  actions: readonly GuideNavTarget[];
}

export interface GuideScenarioDef {
  id: GuideScenarioId;
  label: string;
  summary: string;
  nodeOrder: readonly GuideNodeId[];
  activeEdges: readonly string[];
}

export const GUIDE_NODE_ITEMS: readonly [GuideNodeDef, ...GuideNodeDef[]] = [
  {
    id: "cockpit",
    rail: "strategic",
    col: 1,
    title: "研究态势舱",
    subtitle: "大盘脉搏与市场广度",
    costTag: "0-Token",
    healthAxis: "market",
    summary: "无需调用模型，集中呈现宏观流动性、长周期筹码分布、Deribit 期权墙、历史条件样本基率与全市场永续广度。",
    steps: [
      "切至左侧栏「研究」，默认以「全市场 · BTC 基准」视角查看四项大盘脉搏，也可按需切换焦点标的。",
      "点选任一脉搏卡或盘面异常信号行，同屏展开宽幅图表，直接核对原始确定性读数。",
      "在「全市场广度与资金选美」按需发起内存扫描，可将关注的领涨或背离标的直接加入自选。",
    ],
    boundaries: [
      {
        q: "为什么广度扫描不写入本地行情库？",
        a: "广度扫描仅在内存中瞬时计算，不改动按交易对隔离的本地 SQLite 行情库，也不占用额外磁盘空间。",
      },
      {
        q: "外部宏观或期权源不可用时会影响本地看盘吗？",
        a: "不会。本地 K 线、筹码分布与历史样本独立计算；外部数据源缺失时界面会标明缺口与原因。",
      },
      {
        q: "为什么行情或期权提示地区受限（HTTP 451）或限流？",
        a: "应用仅沿用系统代理的 HTTP/HTTPS 端口（纯 SOCKS5 需在代理软件中开启 HTTP 或混合端口）。Binance 永续与 Deribit 期权常限制美/加/英/荷/新/港/日出口，建议优先切换至台湾或非受限欧洲节点；Yahoo 跨资产遇共享出口限流时会自动尝试备用主机与冷备源。",
      },
    ],
    actions: [
      { kind: "mode", mode: "research", label: "前往战略研究" },
      { kind: "section", section: "diagnostics", label: "检查行情与代理" },
    ],
  },
  {
    id: "research_memo",
    rail: "strategic",
    col: 2,
    title: "战略研报",
    subtitle: "2–8 周框架与联网验真",
    costTag: "AI",
    healthAxis: "model",
    summary: "整合态势舱的确定性证据与可选联网信源，生成 2–8 周战略备忘录，明确三情景推演、区划价格带与失效条件。",
    steps: [
      "在研究态势舱发起「全维战略大盘研报」或三类专题深研，系统自动装配上下文，无需手动编写提示词。",
      "开启联网验真时，模型会将外部信息与本地资金流、宏观分位交叉核对，并标出背离与过时信源。",
      "成稿自动分配只读归档编号（PX-SR），支持导出 HTML、Markdown 或 PDF（桌面版直出纵向 A4），也可带入会话继续追问。",
    ],
    boundaries: [
      {
        q: "如何接入外部模型生成的研报？",
        a: "点击态势舱右上「外部 AI」，可读取本地免密钥事实快照，并将外部成稿经格式校验导回为带编号的研报与基线。",
      },
      {
        q: "导出的 PDF 与 HTML 为什么默认折叠底部溯源抽屉？",
        a: "用于保持主文版面紧凑；HTML 在浏览器中仍可点击展开完整反证与溯源台账，PDF 保留单行摘要提示。",
      },
    ],
    actions: [
      { kind: "mode", mode: "research", label: "前往战略研究" },
      { kind: "section", section: "models", label: "配置分析模型" },
    ],
  },
  {
    id: "strategic_anchor",
    rail: "strategic",
    col: 3,
    title: "战略基线卡",
    subtitle: "周期护栏与隔离注入",
    costTag: "0-Token",
    healthAxis: "none",
    summary: "从战略研报提炼出的结构化大周期基准，记录方向偏置、战略区划带与证伪条件，启用后按角色隔离注入战术层。",
    steps: [
      "在战略研报右侧票据核对证伪价，点击「设为生效战略基线」启用全局或单标的护栏。",
      "可将战略证伪价直接绑定为本机 4h 收盘触价提醒，越过边界时自动发出通知。",
      "同一作用域仅保留一张生效基线；当价格或宏观失效条件触发时，基线会在战术分析启动前自动停用并提示原因。",
    ],
    boundaries: [
      {
        q: "启用战略基线后，战术分析会盲目跟随大周期方向吗？",
        a: "不会。注入按角色严格隔离：技术与情绪角色完全盲测，多空角色仅见方向中立的价格带，由终审角色权衡战略与战术之间的张力。",
      },
    ],
    actions: [{ kind: "mode", mode: "research", label: "查看研究档案" }],
  },
  {
    id: "canvas_recognition",
    rail: "tactical",
    col: 1,
    title: "画布与识别",
    subtitle: "手绘输入与结构扫描",
    costTag: "0-Token",
    healthAxis: "market",
    summary: "图表、手绘标注与自动结构识别共用同一画布；图上可见的线条与备注会以结构化快照进入后续分析。",
    steps: [
      "在左栏检索并选中自选标的，于画布切换周期、叠加所需指标，并绘制支阻、趋势线、通道、斐波那契或风报框；随时可从左下角「行情库」快速预热常用大周期或补下全周期历史。",
      "切至右栏「识别」，查看基于本地已收盘 K 线计算的趋势、支阻、筹码 POC 与价值区、形态及背离结果。",
      "识别条目默认不写入画布：悬停或「预览本组」可虚线对照，确认采纳后再点击「上图」转为手绘资产。",
    ],
    boundaries: [
      {
        q: "哪些画布对象会进入分析？",
        a: "仅当前分析周期、数据窗口内且处于可见状态的资产会进入快照；隐藏图层与其他周期对象不会被带入。",
      },
      {
        q: "识别卡片上的「盘中已击穿」表示什么？",
        a: "结构识别固定锚定已收盘 K 线，避免盘中反复跳变；当最新未收盘价格已越过结构边界时，系统会额外标出该状态。",
      },
    ],
    actions: [
      { kind: "mode", mode: "workspace", label: "前往工作台" },
      { kind: "section", section: "data", label: "管理本地行情" },
    ],
  },
  {
    id: "analysis",
    rail: "tactical",
    col: 2,
    title: "多角色分析",
    subtitle: "双盲论证与风控核查",
    costTag: "AI",
    healthAxis: "model",
    summary: "将确定性指标、筹码与期现流、画布快照及候选方案交由多角色并行推演，再经终审裁决与数值一致性审计落库。",
    steps: [
      "在右栏「分析」选定主周期与参考周期，选择流派预设、自定义指标组合或无指标纯裸 K 模式。",
      "按需关联历史报告以延续追踪，并填入本金与单笔风险比例用于确定性仓位换算。",
      "启动后技术与情绪先行评估，多空双盲论证，终审给出裁决并通过质量核验后生成报告。",
    ],
    boundaries: [
      {
        q: "为什么分析结论有时停留在「右侧挂单观察」或「观望」？",
        a: "所有方案的入场、止损与目标均须锚定确定性价位，并通过盈亏比与风控护栏（含盘中影线触损与 0.5 ATR 噪声区保护）；条件不足时不勉强给出执行单。",
      },
    ],
    actions: [
      { kind: "mode", mode: "workspace", label: "前往工作台" },
      { kind: "section", section: "models", label: "检查模型与提示词" },
    ],
  },
  {
    id: "tactical_report",
    rail: "tactical",
    col: 3,
    title: "战术报告与印章",
    subtitle: "结论、价位尺与回放",
    costTag: "0-Token",
    healthAxis: "none",
    summary: "以单张双栏版式呈现终审结论、执行或观察预案、四章因果正文、空间价位尺、事后路径核验与个人执行决定。",
    steps: [
      "在右栏「报告」点选列表即可在画布虚线预览方案价位，点击「打开」进入完整报告页。",
      "结合价位尺与正文作出独立判断，按需记录个人执行决定（采纳 / 调整 / 放弃）及备注。",
      "每份报告自动分配只读归档编号（PX-TA），支持导出 HTML、Markdown 或 PDF，并可随时查看事后 K 线回放核验。",
    ],
    boundaries: [
      {
        q: "记录「个人执行决定」会改写原报告内容吗？",
        a: "不会。个人决定单独持久化存储，原始报告正文、模型自评与事后核验保持不可篡改、可追溯。",
      },
    ],
    actions: [{ kind: "mode", mode: "workspace", label: "前往工作台" }],
  },
  {
    id: "chat_alerts",
    rail: "tactical",
    col: 4,
    title: "会话与本机提醒",
    subtitle: "持仓推演与后台守护",
    costTag: "0-Token / AI",
    healthAxis: "model",
    summary: "围绕已有战术报告、战略研报、画布与持仓继续追问推演；配合本机触价提醒与系统托盘将计划落实到日常跟踪。",
    steps: [
      "从报告页或战略研报页点击「在会话中提问」，或在右栏「会话」引用报告进行成稿漂移对比、移损、分批止盈与加仓试算。",
      "在画布资产或报告方案票据上创建本机触价提醒，按需选择「盘中即触」或「收盘确认」模式。",
      "便携桌面版点击关闭默认隐藏至系统托盘以保持提醒在线；彻底退出请右键托盘图标选择「退出 Prophex」。",
    ],
    boundaries: [
      {
        q: "会话助手会修改画布或替我下单吗？",
        a: "不会。所有会话工具均为只读查询与确定性试算，不改写用户画布图层，也不连接交易账户。",
      },
      {
        q: "升级版本或更换设备时如何备份数据？",
        a: "从系统托盘彻底退出后，完整复制同级 data/ 目录（含 prophex.db、market-data/ 与 encryption.key）即可迁移。",
      },
    ],
    actions: [
      { kind: "mode", mode: "workspace", label: "前往工作台" },
      { kind: "section", section: "data", label: "查看数据目录" },
    ],
  },
] as const;

export const GUIDE_SCENARIO_ITEMS: readonly [GuideScenarioDef, ...GuideScenarioDef[]] = [
  {
    id: "all",
    label: "完整链路",
    summary: "上轨建立 2–8 周宏观与大盘基准，下轨推进单标的图表分析、报告与复盘，两层经角色隔离单向衔接。",
    nodeOrder: [
      "cockpit",
      "research_memo",
      "strategic_anchor",
      "canvas_recognition",
      "analysis",
      "tactical_report",
      "chat_alerts",
    ],
    activeEdges: [
      "cockpit-research_memo",
      "research_memo-strategic_anchor",
      "strategic_anchor-analysis",
      "canvas_recognition-analysis",
      "analysis-tactical_report",
      "tactical_report-chat_alerts",
    ],
  },
  {
    id: "macro_first",
    label: "宏观定调",
    summary: "先在研究态势舱核对免模型的大盘脉搏与市场广度，再生成战略研报并启用基线，为后续单标的分析设定大周期边界。",
    nodeOrder: ["cockpit", "research_memo", "strategic_anchor"],
    activeEdges: ["cockpit-research_memo", "research_memo-strategic_anchor"],
  },
  {
    id: "trade_plan",
    label: "单标的分析",
    summary: "在画布绘制关键位并对照自动识别，运行多角色分析（自动校验已生效的战略基线），再从报告设立本机触价提醒。",
    nodeOrder: ["canvas_recognition", "analysis", "tactical_report", "chat_alerts"],
    activeEdges: [
      "strategic_anchor-analysis",
      "canvas_recognition-analysis",
      "analysis-tactical_report",
      "tactical_report-chat_alerts",
    ],
  },
  {
    id: "manage_review",
    label: "持仓与复盘",
    summary: "在战术报告核对事后路径并记录个人决定，转入会话推演移损或分批止盈，必要时引用原报告开展下一轮分析。",
    nodeOrder: ["tactical_report", "chat_alerts", "analysis"],
    activeEdges: ["analysis-tactical_report", "tactical_report-chat_alerts"],
  },
  {
    id: "zero_token",
    label: "免模型看盘",
    summary: "无需配置或消耗模型额度，即可使用大盘脉搏、内存广度扫描、K 线绘图、确定性结构识别与本机触价提醒。",
    nodeOrder: ["cockpit", "canvas_recognition", "chat_alerts"],
    activeEdges: [],
  },
] as const;
