import type { Dispatch, SetStateAction } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button/Button";
import { Select } from "@/ui/primitives/select/Select";
import { TextInput } from "@/ui/primitives/text-input/TextInput";
import type {
  DeepSeekModelResponse,
  PromptTemplateResponse,
  SettingsDataResponse,
} from "@/ui/domains/settings/settings-client";
import { formatTimestampOrDash as formatTimestamp } from "@/ui/lib/presentation";

import { languageCopy, THINKING_LEVEL_OPTIONS, type PromptLanguage } from "./settings-page-utils";
import { SettingsChatPane } from "./SettingsChatPanel";
import { SettingsPromptEditor } from "./SettingsPromptEditor";

type Props = {
  activeTemplate: PromptTemplateResponse | null;
  availableModels: string[];
  busyAction: string | null;
  chat: SettingsDataResponse["chat_model"];
  copy: ReturnType<typeof languageCopy>;
  draftKey: string;
  lastProbeAt: string | null;
  model: DeepSeekModelResponse;
  modelAction: (kind: "test" | "models" | "clear") => Promise<void>;
  patchModel: (patch: Partial<DeepSeekModelResponse>) => void;
  pill: { label: string; tone: string };
  setActiveTemplateId: Dispatch<SetStateAction<string>>;
  setConfirmation: Dispatch<SetStateAction<"clear-key" | "reset-settings" | null>>;
  setDraftKey: Dispatch<SetStateAction<string>>;
  setRulesOpen: Dispatch<SetStateAction<boolean>>;
  templateLanguage: PromptLanguage;
  templates: PromptTemplateResponse[];
  updateChatModel: (patch: Partial<SettingsDataResponse["chat_model"]>) => void;
  visionModels: string[];
};

export function SettingsModelPanel(props: Props) {
  const {
    activeTemplate,
    availableModels,
    busyAction,
    chat,
    copy,
    draftKey,
    lastProbeAt,
    model,
    modelAction,
    patchModel,
    pill,
    setActiveTemplateId,
    setConfirmation,
    setDraftKey,
    setRulesOpen,
    templateLanguage,
    templates,
    updateChatModel,
    visionModels,
  } = props;
  const t = useT();

  return (
    <div className="model-settings-layout">
      <section className="settings-group settings-group--model-cards settings-group--primary">
        <div className="settings-group__head">
          <div>
            <h3>{t("模型可用性")}</h3>
          </div>
        </div>
        <section className="model-card model-card--deepseek">
          <div className="model-card__head">
            <div>
              <h4>DeepSeek</h4>
            </div>
            <div className="model-card__head-meta">
              <span className="settings-status-tag">
                <span aria-hidden="true" className={`settings-status-dot settings-status-dot--${pill.tone}`} />
                <span>{t(pill.label)}</span>
              </span>
              <span className="model-card__probe">
                {t("{state} · 最近探测 {time}", {
                  state: model.api_key_present ? t("密钥已配置") : t("密钥未配置"),
                  time: formatTimestamp(lastProbeAt),
                })}
              </span>
            </div>
          </div>

          <div className="model-card__shared-row">
            <div className="settings-field">
              <span className="settings-field__label">{t("API 密钥")}</span>
              <TextInput
                className="settings-input"
                aria-label={t("DeepSeek API 密钥")}
                type="password"
                autoComplete="off"
                name="deepseek-api-key"
                disabled={busyAction !== null}
                value={draftKey}
                placeholder={model.api_key_present ? t("已保存密钥，输入新值以替换") : t("输入 DeepSeek API 密钥")}
                onChange={(event) => setDraftKey(event.target.value)}
              />
            </div>
            <div className="settings-field">
              <span className="settings-field__label">{t("接口地址")}</span>
              <TextInput
                className="settings-input"
                aria-label={t("DeepSeek 接口地址")}
                autoComplete="off"
                name="deepseek-base-url"
                disabled={busyAction !== null}
                value={model.base_url}
                onChange={(event) => patchModel({ base_url: event.target.value })}
              />
            </div>
          </div>

          <div className="model-card__split-layout">
            <section className="model-card__split-pane">
              <span className="model-card__pane-title">{t("分析模型")}</span>
              {availableModels.length > 0 && !availableModels.includes(model.model) ? (
                <p className="settings-field__field-error" role="alert">
                  {t("当前分析模型 {model} 未在 /models 返回，请重选；保存不会阻止，但分析启动会被阻止。", {
                    model: model.model,
                  })}
                </p>
              ) : null}
              <div className="model-card__field-grid">
                <div className="settings-field">
                  <span className="settings-field__label">{t("模型")}</span>
                  <Select
                    ariaLabel={t("DeepSeek 模型")}
                    disabled={busyAction !== null}
                    value={model.model}
                    onValueChange={(value) => patchModel({ model: value })}
                    options={(availableModels.includes(model.model)
                      ? availableModels
                      : [model.model, ...availableModels]
                    ).map((value) => ({
                      value,
                      label: value,
                    }))}
                  />
                </div>
                <div className="settings-field">
                  <span className="settings-field__label">{t("思考等级")}</span>
                  <Select
                    ariaLabel={t("分析模型思考等级")}
                    disabled={busyAction !== null}
                    value={model.thinking_level}
                    options={THINKING_LEVEL_OPTIONS.map((option) => ({
                      ...option,
                      label: t(option.label, undefined, `thinking.${option.value}`),
                    }))}
                    onValueChange={(value) =>
                      patchModel({ thinking_level: value as DeepSeekModelResponse["thinking_level"] })
                    }
                  />
                </div>
              </div>
            </section>
            <SettingsChatPane
              availableModels={availableModels}
              busy={busyAction !== null}
              chat={chat}
              updateChatModel={updateChatModel}
              visionModels={visionModels}
            />
          </div>

          <div className="model-card__footer">
            <div className="model-card__actions">
              <Button
                size="compact"
                variant="danger-ghost"
                onClick={() => setConfirmation("clear-key")}
                disabled={busyAction !== null || (!model.api_key_present && !draftKey.trim())}
              >
                {busyAction === "clear" ? t("清除中…") : t("清除密钥")}
              </Button>
              <div className="model-card__actions-end">
                <Button
                  size="compact"
                  variant="quiet"
                  onClick={() => void modelAction("models")}
                  disabled={busyAction !== null}
                >
                  {busyAction === "models" ? t("刷新中…") : t("刷新模型")}
                </Button>
                <Button
                  size="compact"
                  variant="quiet"
                  onClick={() => void modelAction("test")}
                  disabled={busyAction !== null}
                >
                  {busyAction === "test" ? t("测试中…") : t("测试连接")}
                </Button>
              </div>
            </div>
          </div>
        </section>
      </section>
      <SettingsPromptEditor
        activeTemplate={activeTemplate}
        copy={copy}
        setActiveTemplateId={setActiveTemplateId}
        setRulesOpen={setRulesOpen}
        templateLanguage={templateLanguage}
        templates={templates}
      />
    </div>
  );
}
