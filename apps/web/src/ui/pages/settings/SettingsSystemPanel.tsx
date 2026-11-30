import { SegmentedControl } from "@/ui/primitives/segmented-control/SegmentedControl";
import { TextInput } from "@/ui/primitives/text-input/TextInput";
import { useT } from "@/ui/lib/i18n/ui-language";
import { normalizeOutputLanguage } from "@/ui/lib/output-language";
import {
  SYSTEM_INTERVAL_LIMITS,
  WORKFLOW_TIMEOUT_LIMITS,
  type SystemIntervalField,
  type WorkflowTimeoutField,
} from "./constants";
import type { SettingsDataResponse } from "./settings-client";
import type { PromptLanguage } from "./settings-page-utils";

type NumericField = WorkflowTimeoutField | SystemIntervalField;
type NumericLimit = {
  min: number;
  max: number;
  step: number;
  recommended: string;
  title: string;
  description: string;
};

/** 一行数值设置：超时与刷新间隔两段用的是同一行模板，只是限值与取值处不同。 */
function SettingsNumericRow({
  busy,
  field,
  limit,
  onChange,
  onCommit,
  value,
}: {
  busy: boolean;
  field: NumericField;
  limit: NumericLimit;
  onChange: (value: string) => void;
  onCommit: () => void;
  value: string;
}) {
  const t = useT();
  return (
    <label className="settings-action-row settings-timeout-row" htmlFor={field}>
      <span className="settings-action-row__meta">
        <strong>{t(limit.title)}</strong>
        <span>
          {limit.description
            ? `${t(limit.description)} · ${t("推荐 {seconds} 秒", { seconds: limit.recommended })}`
            : t("推荐 {seconds} 秒", { seconds: limit.recommended })}
        </span>
      </span>
      <TextInput
        id={field}
        className="settings-input settings-timeout-input"
        type="number"
        min={limit.min}
        max={limit.max}
        step={limit.step}
        disabled={busy}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onBlur={onCommit}
      />
    </label>
  );
}

type Props = {
  busyAction: string | null;
  changeLanguage: (language: PromptLanguage) => void;
  commitDefaultRisk: () => void;
  commitNumericDraft: (field: NumericField) => void;
  currentSettings: SettingsDataResponse;
  numericDrafts: Partial<Record<NumericField, string>>;
  setDefaultRisk: (value: string) => void;
  updateNumericDraft: (field: NumericField, value: string) => void;
};

/** 设置页「系统」：语言、默认单笔风险、刷新与同步、超时保护。数据/诊断/关于各有自己的分栏。 */
export function SettingsSystemPanel(props: Props) {
  const {
    busyAction,
    changeLanguage,
    commitDefaultRisk,
    commitNumericDraft,
    currentSettings,
    numericDrafts,
    setDefaultRisk,
    updateNumericDraft,
  } = props;
  const t = useT();
  const timeoutFields = Object.keys(WORKFLOW_TIMEOUT_LIMITS) as WorkflowTimeoutField[];
  const intervalFields = Object.keys(SYSTEM_INTERVAL_LIMITS) as SystemIntervalField[];
  return (
    <div className="system-tools-page">
      <section className="system-panel">
        <div className="system-panel__head">
          <div>
            <h3>{t("语言")}</h3>
          </div>
        </div>
        <div className="settings-action-list settings-action-list--tools">
          <div className="settings-action-row settings-action-row--control">
            <div className="settings-action-row__meta">
              <strong>{t("输出与提示词语言")}</strong>
              {/* 事实已变：界面文案现在**跟随**这个设置（整个壳由 UiLanguageProvider 驱动）。
                  旧句「界面文案不随它切换」是死声明（AGENTS §2），已随本次一起换掉。 */}
              <span>{t("决定分析输出、角色提示词与界面文案的语言。")}</span>
            </div>
            <SegmentedControl
              value={normalizeOutputLanguage(currentSettings.system.language)}
              onValueChange={(value) => changeLanguage(value as PromptLanguage)}
              options={[
                { label: "中文", value: "zh-CN" },
                { label: "English", value: "en-US" },
              ]}
              size="default"
              disabled={busyAction !== null}
              ariaLabel={t("输出与提示词语言")}
            />
          </div>
        </div>
      </section>
      <section className="system-panel">
        <div className="system-panel__head">
          <div>
            <h3>{t("交易")}</h3>
          </div>
        </div>
        <div className="settings-action-list settings-action-list--tools">
          <label className="settings-action-row settings-timeout-row" htmlFor="default-risk-percent">
            <span className="settings-action-row__meta">
              <strong>{t("默认单笔风险（%）")}</strong>
              <span>{t("每次分析预填这个值；本次分析可以在右栏覆盖它。")}</span>
            </span>
            <TextInput
              id="default-risk-percent"
              className="settings-input settings-timeout-input"
              disabled={busyAction !== null}
              inputMode="decimal"
              onBlur={commitDefaultRisk}
              onChange={(event) => setDefaultRisk(event.target.value)}
              type="text"
              value={currentSettings.trading_profile.risk_per_trade_percent}
            />
          </label>
        </div>
      </section>
      <section className="system-panel">
        <div className="system-panel__head">
          <div>
            <h3>{t("刷新与同步")}</h3>
          </div>
        </div>
        <div className="settings-action-list settings-action-list--tools settings-timeout-list">
          {intervalFields.map((field) => (
            <SettingsNumericRow
              key={field}
              busy={busyAction !== null}
              field={field}
              limit={SYSTEM_INTERVAL_LIMITS[field]}
              value={numericDrafts[field] ?? String(currentSettings.system[field])}
              onChange={(value) => updateNumericDraft(field, value)}
              onCommit={() => commitNumericDraft(field)}
            />
          ))}
        </div>
      </section>
      <section className="system-panel">
        <div className="system-panel__head">
          <div>
            <h3>{t("超时保护")}</h3>
          </div>
        </div>
        <div className="settings-action-list settings-action-list--tools settings-timeout-list">
          {timeoutFields.map((field) => (
            <SettingsNumericRow
              key={field}
              busy={busyAction !== null}
              field={field}
              limit={WORKFLOW_TIMEOUT_LIMITS[field]}
              value={numericDrafts[field] ?? String(currentSettings.workflow_defaults[field])}
              onChange={(value) => updateNumericDraft(field, value)}
              onCommit={() => commitNumericDraft(field)}
            />
          ))}
        </div>
      </section>
    </div>
  );
}
