/**
 * 设置页「会话模型」pane。
 *
 * 只保留模型与会话思考等级；温度/Top P/最大输出不再暴露。key/base_url 复用分析模型。
 */

import { chatModelLabel } from "@/ui/lib/chat-model-label";
import { useT } from "@/ui/lib/i18n/ui-language";
import { Select } from "@/ui/primitives/select/Select";

import { THINKING_LEVEL_OPTIONS } from "./settings-page-utils";
import type { SettingsDataResponse } from "./settings-client";

type ChatModelResponse = SettingsDataResponse["chat_model"];

export function SettingsChatPane({
  availableModels,
  visionModels,
  busy,
  chat,
  updateChatModel,
}: {
  availableModels: string[];
  /** 能读图的模型 id；空清单表示网关没报告，不标「仅文本」。 */
  visionModels: string[];
  busy: boolean;
  chat: ChatModelResponse;
  updateChatModel: (patch: Partial<ChatModelResponse>) => void;
}) {
  const t = useT();
  const models = availableModels.includes(chat.model) ? availableModels : [chat.model, ...availableModels];

  return (
    <section className="model-card__split-pane" aria-label={t("会话模型")}>
      <span className="settings-field__label">{t("会话模型")}</span>
      {availableModels.length > 0 && !availableModels.includes(chat.model) ? (
        <p className="settings-field__field-error" role="alert">
          {t("当前会话模型 {model} 未在 /models 返回，请重选；保存不会阻止，但新建会话（使用此模型）或发送会被阻止。", {
            model: chat.model,
          })}
        </p>
      ) : null}
      <div className="model-card__field-grid">
        <div className="settings-field settings-field--full">
          <span className="settings-field__label">{t("模型")}</span>
          <Select
            ariaLabel={t("会话模型")}
            disabled={busy}
            value={chat.model}
            options={models.map((model) => ({
              value: model,
              label: chatModelLabel(model, visionModels),
            }))}
            onValueChange={(model) => updateChatModel({ model })}
          />
        </div>
        <div className="settings-field settings-field--full">
          <span className="settings-field__label">{t("思考等级")}</span>
          <Select
            ariaLabel={t("会话模型思考等级")}
            disabled={busy}
            value={chat.thinking_level}
            options={THINKING_LEVEL_OPTIONS.map((option) => ({
              ...option,
              label: t(option.label, undefined, `thinking.${option.value}`),
            }))}
            onValueChange={(level) => updateChatModel({ thinking_level: level as ChatModelResponse["thinking_level"] })}
          />
        </div>
      </div>
    </section>
  );
}
