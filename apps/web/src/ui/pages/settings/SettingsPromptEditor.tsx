import type { Dispatch, SetStateAction } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button/Button";
import type { PromptTemplateResponse } from "./settings-client";
import { languageCopy, PROMPT_GROUPS, type PromptLanguage } from "./settings-page-utils";

/**
 * 「角色提示词」那一节：左侧按组导航、右侧只读模板正文。
 *
 * 单独成文件是为了把两层嵌套的列表映射从模型卡片那一页里移出去；DOM、类名与文案逐字未变。
 */
export function SettingsPromptEditor({
  activeTemplate,
  copy,
  setActiveTemplateId,
  setRulesOpen,
  templateLanguage,
  templates,
}: {
  activeTemplate: PromptTemplateResponse | null;
  copy: ReturnType<typeof languageCopy>;
  setActiveTemplateId: Dispatch<SetStateAction<string>>;
  setRulesOpen: Dispatch<SetStateAction<boolean>>;
  templateLanguage: PromptLanguage;
  templates: PromptTemplateResponse[];
}) {
  const t = useT();
  return (
    <section className="settings-group">
      <div className="settings-group__head settings-group__head--secondary">
        <div>
          <h3 className="type-title-lg">{copy.title}</h3>
        </div>
        <div className="flex items-center gap-2">
          <Button size="compact" variant="ghost" onClick={() => setRulesOpen(true)}>
            {copy.viewRules}
          </Button>
        </div>
      </div>
      {activeTemplate ? (
        <div className="prompt-editor-shell">
          <aside className="prompt-editor-sidebar">
            {PROMPT_GROUPS.map((group) => {
              const groupTemplates = templates.filter((template) => template.group === group.id);
              if (!groupTemplates.length) return null;
              return (
                <section key={group.id} className="prompt-editor-group">
                  <div className="prompt-editor-group__title">
                    {templateLanguage === "en-US" ? group.enLabel : group.zhLabel}
                  </div>
                  <div className="prompt-editor-group__list">
                    {groupTemplates.map((template) => {
                      const selected = template.template_id === activeTemplate.template_id;
                      return (
                        <button
                          key={template.template_id}
                          type="button"
                          className={`prompt-editor-nav${selected ? " is-active" : ""}`}
                          aria-current={selected ? "page" : undefined}
                          onClick={() => setActiveTemplateId(template.template_id)}
                        >
                          <div className="prompt-editor-nav__copy">
                            <strong>{template.title}</strong>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </section>
              );
            })}
          </aside>
          <section className="prompt-editor-panel">
            <div className="prompt-editor-panel__head">
              <div className="prompt-editor-panel__intro">
                <h4>{activeTemplate.title}</h4>
                <p>{activeTemplate.description}</p>
              </div>
            </div>
            <div className="prompt-editor-panel__summary">
              <div className="prompt-editor-panel__setting">
                <span className="prompt-editor-panel__setting-label">{copy.boundary}</span>
                <div className="prompt-editor-panel__boundary-card">{activeTemplate.boundary_copy}</div>
              </div>
              <p className="prompt-editor-panel__readonly-note">{copy.readOnlyNote}</p>
            </div>
            <div className="prompt-editor-panel__body">
              <div className="prompt-editor-panel__body-head">
                <span>{copy.content}</span>
              </div>
              {/* 纯展示块，不是输入框：可编辑的文本框会承诺一件这里做不到的事
                  （模板住在网关代码里，见 `languageCopy` 的 readOnlyNote）。 */}
              <pre className="prompt-editor-panel__template-text">{activeTemplate.default_template}</pre>
            </div>
          </section>
        </div>
      ) : (
        <p className="model-card__shared-hint">{t("当前语言没有角色提示词可显示。")}</p>
      )}
    </section>
  );
}
