import type { OutputLanguage, PromptTemplateGroupId } from "@/generated/gateway-contracts";
import { normalizeOutputLanguage } from "@/ui/lib/output-language";
import type { DeepSeekModelResponse, SettingsDataResponse, ThinkingLevel } from "@/ui/domains/settings/settings-client";

/** 分析与 Chat 共用的思考等级选项：off 关闭，其余开启并发送 effort。 */
export const THINKING_LEVEL_OPTIONS: Array<{ value: ThinkingLevel; label: string }> = [
  { value: "off", label: "关闭" },
  { value: "low", label: "低" },
  { value: "high", label: "高" },
  { value: "max", label: "最高" },
];

/** 提示词模板语言：值域与报告输出语言**同一份**（网关那侧也是同一个 Literal），这里只是本地概念名。 */
export type PromptLanguage = OutputLanguage;
type InspectorKind = "content" | "logs";
type InspectorGroup = { heading: string; rows: Array<[string, string]> };
/** 许可正文是法律原文（逐字保留）；在用户打开许可说明时按需动态加载。 */
export type InspectorDetail = { label: string; loadText: (language: OutputLanguage) => Promise<string> };
/**
 * `kind` 是**分支判别式**，`title` 只是那句话。若按 `title === "应用日志"` 这类中文串选面板，
 * 改一次标题就会把面板静默渲染成空白，而任何门禁都不会红。
 *
 * `groups` / `details` 把许可与第三方声明直接带进界面：用户不必去仓库里翻 `notices/`。
 * 项目 Apache-2.0 与例外全文由 Vite `?raw` 从仓库根目录导入，所以只有一份真值，不会在 UI 里再抄一遍。
 */
export type InspectorContent = {
  kind: InspectorKind;
  title: string;
  rows: Array<[string, string]>;
  groups?: InspectorGroup[];
  details?: InspectorDetail[];
};

export const PROMPT_GROUPS: Array<{ id: PromptTemplateGroupId; zhLabel: string; enLabel: string }> = [
  { id: "core_analysis", zhLabel: "基础分析", enLabel: "Core analysis" },
  { id: "debate_and_judge", zhLabel: "辩论与裁决", enLabel: "Debate and judge" },
  { id: "final_convergence", zhLabel: "最终收敛", enLabel: "Final convergence" },
  { id: "trading_style", zhLabel: "交易风格", enLabel: "Trading style" },
  { id: "chat_assistant", zhLabel: "会话助手", enLabel: "Session assistant" },
];

/** 计数一律按 en-US 分组：界面文案是中文，但"12,345 根"这台机器与那台机器必须一样。 */
export function formatCount(value: number): string {
  return value.toLocaleString("en-US");
}

async function loadLicenseDetailText(language: OutputLanguage): Promise<string> {
  const { buildLicenseDetailText } = await import("./settings-licenses");
  return buildLicenseDetailText(language);
}

export const INSPECTORS: Record<"disclaimer" | "data" | "key" | "license", InspectorContent> = {
  disclaimer: {
    kind: "content",
    title: "免责声明说明",
    rows: [
      ["用途边界", "系统仅提供研究辅助与结构化分析，不构成投资建议。"],
      ["执行责任", "开平仓、仓位和杠杆决策须由你自行确认并承担结果。"],
      ["风险认知", "极端波动、流动性变化和接口异常可能让结论快速失效。"],
    ],
  },
  data: {
    kind: "content",
    title: "数据发送说明",
    rows: [
      ["发送内容", "当前分析所需的市场快照、技术事实、历史引用、仓位参数与角色提示词。"],
      ["不发送内容", "本地日志、SQLite 数据库原始文件和未被纳入当前分析的其他页面内容。"],
      ["调用目的", "仅用于生成当前分析链所需的严格 JSON 结构化输出。"],
    ],
  },
  key: {
    kind: "content",
    title: "密钥存储说明",
    rows: [
      ["保存方式", "DeepSeek API Key 仅保存在本地 Gateway 设置中，设置页不会回显原值。"],
      ["清除动作", "清除密钥后模型状态回到待配置，后续分析无法启动。"],
    ],
  },
  license: {
    kind: "content",
    title: "许可与第三方声明",
    rows: [
      ["项目许可", "Apache-2.0；完整文本见下方。"],
      ["第三方组件", "下列为本机实际使用的第三方组件与许可名。"],
    ],
    groups: [
      {
        heading: "Python 运行时",
        rows: [
          ["Web 框架", "FastAPI（MIT）· Starlette（BSD-3-Clause）· Uvicorn（BSD-3-Clause）"],
          ["数据与模型", "Pydantic / pydantic-core（MIT）"],
          ["网络", "httpx / httpcore（BSD-3-Clause）· h11（MIT）· websockets（BSD-3-Clause）"],
          ["加密", "cryptography（Apache-2.0 OR BSD-3-Clause）"],
        ],
      },
      {
        heading: "前端运行时",
        rows: [
          ["UI", "React / React DOM 19（MIT）· @radix-ui/react-dialog / react-select（MIT）"],
          ["画布", "KLineCharts 10（Apache-2.0，带 NOTICE）"],
          ["样式", "class-variance-authority（Apache-2.0）· clsx（MIT）· tailwind-merge（MIT）"],
          ["图标", "lucide-react（ISC）"],
        ],
      },
      {
        heading: "随包运行时",
        rows: [
          ["解释器", "CPython 3.12.13（PSF-2.0）· pip 25.0.1（MIT）"],
          [
            "原生库",
            "OpenSSL 3.5.5（Apache-2.0）· libffi（MIT）· expat（MIT）· zlib（zlib 许可）· Tcl/Tk 8.6（BSD 风格）· SQLite 3.50.4（公有领域）",
          ],
          ["系统运行库", "Microsoft VC runtime（微软专有再分发条款，不是开源许可）"],
        ],
      },
      {
        heading: "许可例外",
        rows: [
          ["MPL-2.0", "certifi、pathspec"],
          ["PSF-2.0", "typing_extensions、CPython"],
          ["双许可", "cryptography（Apache-2.0 OR BSD-3-Clause）· packaging（Apache-2.0 OR BSD-2-Clause）"],
        ],
      },
    ],
    details: [
      {
        label: "许可全文（项目 Apache-2.0 + 例外）",
        loadText: loadLicenseDetailText,
      },
    ],
  },
};

function modelRuntimeStateFromModel(model: DeepSeekModelResponse): ModelRuntimeState {
  // 这一路是"没有诊断结论时"的回退，用的仍是**同一套状态词**：措辞与色调取自那张共享表，
  // 这里只把持久化的事实映射成状态。`pending` 只是"还没探测过"，推不出"没配密钥"——
  // 那件事只有 `api_key_present` 知道，这句不能写成无条件的"待配置"。
  if (model.runtime_status === "connected") return "connected";
  if (model.runtime_status === "failed") return "failed";
  if (model.runtime_status === "pending") return model.api_key_present ? "probing" : "unconfigured";
  // 没见过的状态串：不替它下"失败"这个结论。
  return "unknown";
}

export function runtimePill(model: DeepSeekModelResponse): ModelRuntimePill {
  return MODEL_PILL_BY_STATE[modelRuntimeStateFromModel(model)] ?? { label: "状态未知", tone: "attention" };
}

/** 左侧栏底轨模型状态五档单一真源：字长与「模型状态未知」齐平，确保与网关、行情库共处同一行。 */
export const SIDEBAR_MODEL_RUNTIME_LABELS: Record<ModelRuntimeState, string> = {
  connected: "模型状态可用",
  probing: "模型检测中",
  unconfigured: "模型待配置",
  failed: "模型连接失败",
  unknown: "模型状态未知",
};

export function runtimeLabel(model: DeepSeekModelResponse): string {
  return SIDEBAR_MODEL_RUNTIME_LABELS[modelRuntimeStateFromModel(model)];
}

type ModelRuntimePill = { label: string; tone: "connected" | "error" | "attention" };

type ModelRuntimeState = "connected" | "probing" | "unconfigured" | "failed" | "unknown";

/**
 * 一次诊断检查背后的**事实**。措辞留给各界面自己定，判据只住这一处——
 * 侧栏曾自己写过一版更粗的同一条规则（把"探测失败"与"没配密钥"合并成"待配置"），
 * 两处规则迟早给出两个答案。
 */
export function modelRuntimeStateFromCheck(
  check: { status: string; reason?: string | null } | null | undefined,
): ModelRuntimeState {
  if (!check) return "unknown";
  if (check.status === "ok") return "connected";
  // 未配置密钥是「待配置」，不是故障：网关把这一档发成 attention+api_key_missing；
  // 判据只认结构化 reason、不看状态档——刷新前的过期摘要里它还是 fail 形状，是同一件事。
  if (check.reason === "api_key_missing") return "unconfigured";
  // attention 且无 reason = 尚未探测；未知不等于失败，不能显示成"待配置"。
  if (check.status === "attention") return "probing";
  if (check.status === "fail") {
    // 不匹配 detail 的中文原文——文案一改判断就静默失效（会把"连接失败"显示成别的）。
    // 缺 reason 的旧响应按"连接失败"处理。
    return "failed";
  }
  // 没见过的状态词：不猜它是失败。
  return "unknown";
}

const MODEL_PILL_BY_STATE: Record<ModelRuntimeState, ModelRuntimePill | null> = {
  connected: { label: "已连接", tone: "connected" },
  probing: { label: "模型检测中", tone: "attention" },
  unconfigured: { label: "待配置", tone: "attention" },
  failed: { label: "连接失败", tone: "error" },
  unknown: null,
};

/**
 * 从诊断摘要中取模型连通性检查（真实探测的当前结论）。
 */
export function diagnosticsModelCheck(
  summary: {
    checks: Array<{ check_id: string; status: string; detail: string; reason?: string | null }>;
  } | null,
) {
  return summary?.checks.find((check) => check.check_id === "deepseek_model") ?? null;
}

/**
 * 由实时诊断检查推导模型胶囊。与侧栏的标签语义同源（同一个 `modelRuntimeStateFromCheck`）：
 * ok → 已连接；attention（未探测）→ 模型检测中；未配置密钥→ 待配置；
 * 已配置但探测失败（fail）→ 连接失败。无检查数据时返回 null，调用方回退到持久化状态。
 */
export function modelPillFromCheck(
  check: { status: string; detail: string; reason?: string | null } | null | undefined,
): ModelRuntimePill | null {
  return MODEL_PILL_BY_STATE[modelRuntimeStateFromCheck(check)];
}

/**
 * 诊断摘要 → 侧栏标签（与心跳路径共用 `SIDEBAR_MODEL_RUNTIME_LABELS`）。摘要为空或无该检查时返回 null。
 */
export function runtimeLabelFromDiagnostics(
  summary: { checks: Array<{ check_id: string; status: string; detail: string; reason?: string | null }> } | null,
): string | null {
  const state = modelRuntimeStateFromCheck(diagnosticsModelCheck(summary));
  return state === "unknown" ? null : SIDEBAR_MODEL_RUNTIME_LABELS[state];
}

/**
 * 模型卡片要显示的「最近探测」时刻。
 *
 * 持久化的 last_checked_at 只在状态**跃迁**时才写入（心跳每 30s 真实探测，状态未变则
 * 不落盘，见 readiness_service._sync_persisted_model_status），所以它可能停留在很旧的时刻；
 * 真正的最近一次探测时刻由诊断检查的 checked_at 承载。诊断未就绪时回退到持久化值。
 */
export function modelProbeTimestamp(
  summary: { checks: Array<{ check_id: string; checked_at?: string | null }> } | null,
  persisted: string | null,
): string | null {
  const check = summary?.checks.find((item) => item.check_id === "deepseek_model");
  return check?.checked_at ?? persisted;
}

/**
 * 分析角色与会话助手的指令文本。**只有一份**（代码那一份）：网关返回的就是当前
 * `system.language` 那一份，没有第二份文本可挑。
 */
export function getTemplates(settings: SettingsDataResponse) {
  return settings.prompt_templates;
}
export function resolveTemplateLanguage(settings: SettingsDataResponse): PromptLanguage {
  return normalizeOutputLanguage(settings.system.language);
}
/**
 * 这一块是**只读查看器**的文案，没有 `default` / `modified` / `restore`（"已修改 /
 * 恢复默认"）的位置——它们只在"用户能改"时才有意义：模板由网关代码拥有，设置页改不动、
 * 也没有"恢复"这个动作，留着三个用不上的词会让这一页看起来还能编辑。
 */
export function languageCopy(language: PromptLanguage) {
  return language === "en-US"
    ? {
        title: "Prompts",
        viewRules: "View rules",
        mechanismTitle: "Prompt execution rules",
        mechanismBody:
          "Analysis roles share the analysis model and strict JSON output; the session assistant uses the session model with streaming tools. Prompts are injected by the system at request time. Role prompts define each role's focus, expression and responsibility boundary, and are maintained in the gateway code.",
        boundary: "Role boundary",
        content: "Template body",
        readOnlyNote: "Prompts live in the gateway code and are not editable here.",
        footer:
          "DeepSeek JSON mode, JSON object validation, data-gap rules and role input boundaries are always controlled by the system. To change a role prompt, edit the default table in the gateway code and restart the gateway.",
      }
    : {
        title: "提示词",
        viewRules: "查看机制",
        mechanismTitle: "提示词执行机制",
        mechanismBody:
          "分析角色共用分析模型并使用严格 JSON 输出；会话助手使用会话模型与流式工具。提示词由系统在请求时注入。角色提示词决定分析重点、表达方式和职责边界，由网关代码维护。",
        boundary: "职责与边界",
        content: "模板正文",
        readOnlyNote: "提示词住在网关代码里，这里只能查看、不能修改。",
        footer:
          "DeepSeek JSON mode、JSON 对象校验、数据缺口规则和角色输入边界始终由系统控制；要调整角色提示词得改网关代码里的默认表，改完重启网关生效。",
      };
}
