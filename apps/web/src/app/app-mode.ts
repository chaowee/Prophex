export type AppMode = "workspace" | "settings" | "report";

/**
 * 设置页的分栏表：侧栏菜单、页面标题与"这一栏有没有草稿"都从这一张表读。
 *
 * 三处各抄一份标题的后果是改一处忘两处；`editable` 决定页头摆不摆保存/重置——
 * 一个只读栏摆上保存按钮，等于承诺一次不会发生的写入（AGENTS §2）。
 */
export const SETTINGS_SECTIONS = [
  { id: "models", title: "模型设置", editable: true },
  { id: "system", title: "系统", editable: true },
  { id: "data", title: "数据", editable: false },
  { id: "diagnostics", title: "诊断", editable: false },
  { id: "about", title: "关于", editable: false },
] as const;

export type SettingsSectionId = (typeof SETTINGS_SECTIONS)[number]["id"];
