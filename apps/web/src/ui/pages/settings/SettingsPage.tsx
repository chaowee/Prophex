import { memo, useEffect } from "react";

import { SETTINGS_SECTIONS, type SettingsSectionId } from "@/ui/lib/settings-sections";
import { formatErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button/Button";
import { SettingsAboutPanel } from "./SettingsAboutPanel";
import { SettingsDataPanel } from "./SettingsDataPanel";
import { SettingsDiagnosticsPanel } from "./SettingsDiagnosticsPanel";
import { SettingsGuidePanel } from "./SettingsGuidePanel";
import { SettingsModelPanel } from "./SettingsModelPanel";
import { SettingsPageModals } from "./SettingsPageModals";
import { SettingsSystemPanel } from "./SettingsSystemPanel";
import { formatCorrectionNotice } from "./settings-draft-utils";
import { useSettingsPageController } from "./use-settings-page-controller";

interface SettingsPageProps {
  activeSection: SettingsSectionId;
  /** 有无未保存的更改越过布尔边界时上报；外壳据此在切走时拦截确认。 */
  onUnsavedChange?: (dirty: boolean) => void;
  /** 保存/重置/清除密钥请求在飞时上报；离开守卫据此拦截离开并禁用丢弃确认。 */
  onMutatingChange?: (mutating: boolean) => void;
  onRuntimeSync: (label: string) => void;
  /** 只读「使用说明」跳转真实页面或设置分栏的可选回调。 */
  onNavigateMode?: (mode: "workspace" | "research") => void;
  onSelectSection?: (section: SettingsSectionId) => void;
  /** 打开全局单一「行情数据」浮层。 */
  onOpenMarketData?: () => void;
}

/** memo：设置页的数据都在自己的控制器里，报价 tick 不该让整页重渲染。 */
export const SettingsPage = memo(function SettingsPage({
  activeSection,
  onUnsavedChange,
  onMutatingChange,
  onRuntimeSync,
  onNavigateMode,
  onSelectSection,
  onOpenMarketData,
}: SettingsPageProps) {
  const controller = useSettingsPageController({ activeSection, onRuntimeSync });
  const t = useT();
  const isMutating =
    controller.busyAction === "save" ||
    controller.busyAction === "reset" ||
    controller.busyAction === "clear" ||
    controller.busyAction === "test" ||
    controller.busyAction === "models";
  useEffect(() => {
    onUnsavedChange?.(controller.hasUnsavedChanges);
  }, [controller.hasUnsavedChanges, onUnsavedChange]);
  useEffect(() => {
    onMutatingChange?.(isMutating);
  }, [isMutating, onMutatingChange]);
  useEffect(
    () => () => {
      onMutatingChange?.(false);
    },
    [onMutatingChange],
  );
  if (!controller.settings) {
    return (
      <div className="settings-page">
        <div
          className={controller.loading ? "settings-feedback" : "settings-feedback settings-feedback--error"}
          role={controller.loading ? "status" : "alert"}
        >
          <strong className={controller.loading ? "shimmer-text" : undefined}>
            {controller.loading ? t("正在加载设置…") : t("设置加载失败")}
          </strong>
          {!controller.loading && controller.loadError ? <span>{formatErrorFact(controller.loadError)}</span> : null}
          {!controller.loading ? (
            <Button
              size="compact"
              onClick={() => {
                controller.setLoading(true);
                void controller.refresh();
              }}
            >
              {t("重新加载")}
            </Button>
          ) : null}
        </div>
      </div>
    );
  }
  const { settings } = controller;
  const activeConfig = SETTINGS_SECTIONS.find((section) => section.id === activeSection) ?? SETTINGS_SECTIONS[0];
  const pageTitle = t(activeConfig.title);
  // 只读面（诊断/关于）与只有立即动作的「数据」不放保存与全局重置：
  // 没有对象可保存时摆一个保存按钮，或摆一记与当前页无关的破坏性重置，都是在承诺不存在的事。
  const canEdit = activeConfig.editable;
  return (
    <div className="settings-page settings-page--system-tools">
      <div className="page-head">
        <div className="page-head__intro">
          <h1>{pageTitle}</h1>
        </div>
        {canEdit || controller.hasUnsavedChanges ? (
          <div className="page-head__actions settings-page__actions">
            {canEdit ? (
              <Button
                size="dense"
                // 与「清除密钥」同一支危险字色：两者都会覆盖/删除已存数据，
                // 入口强调不该与危险度倒挂；确认框仍是最后一道闸；失败结果由 常驻通知说明。
                variant="danger-ghost"
                onClick={() => controller.setConfirmation("reset-settings")}
                disabled={controller.busyAction !== null}
              >
                {t("恢复默认")}
              </Button>
            ) : null}
            {controller.hasUnsavedChanges ? (
              <Button
                size="dense"
                variant="quiet"
                onClick={controller.discardChanges}
                disabled={controller.busyAction !== null}
              >
                {t("放弃更改")}
              </Button>
            ) : null}
            <Button size="dense" onClick={() => void controller.save()} disabled={controller.busyAction !== null}>
              {controller.busyAction === "save"
                ? t("保存中…")
                : controller.hasUnsavedChanges
                  ? t("保存更改")
                  : t("保存设置")}
            </Button>
          </div>
        ) : null}
      </div>
      {settings.capabilities?.settings_payload_unrecoverable ? (
        <div
          className="settings-feedback settings-feedback--error"
          data-testid="settings-payload-unrecoverable"
          role="alert"
        >
          <strong>{t("已存储的设置这次有一段落没有读出来")}</strong>
          <span>
            {
              /* 措辞跟着"分段回落"改准：网关现在一段一判，读不出来的可能只是其中一段，
                 说"这一页显示的是默认值"在另外几段读回来时是假的。 */
              t(
                "读不出来的那一段按默认值显示。本轮启动没有回写库里那一行，但在这一页点保存会覆盖掉；失败原因见 Gateway 日志的 gateway.settings。",
              )
            }
          </span>
        </div>
      ) : null}
      {activeSection === "models" ? (
        <>
          <SettingsModelPanel
            activeTemplate={controller.activeTemplate}
            availableModels={controller.availableModels}
            busyAction={controller.busyAction}
            chat={settings.chat_model}
            copy={controller.copy}
            draftKey={controller.draftKey}
            lastProbeAt={controller.lastProbeAt}
            model={settings.model}
            modelAction={controller.modelAction}
            patchModel={controller.patchModel}
            pill={controller.pill!}
            setActiveTemplateId={controller.setActiveTemplateId}
            setConfirmation={controller.setConfirmation}
            setDraftKey={controller.setDraftKey}
            setRulesOpen={controller.setRulesOpen}
            templateLanguage={controller.templateLanguage}
            templates={controller.templates}
            updateChatModel={controller.updateChatModel}
            visionModels={controller.visionModels}
          />
        </>
      ) : null}
      {activeSection === "system" ? (
        <SettingsSystemPanel
          busyAction={controller.busyAction}
          changeLanguage={controller.changeLanguage}
          commitDefaultRisk={controller.commitDefaultRisk}
          commitNumericDraft={controller.commitNumericDraft}
          currentSettings={settings}
          numericDrafts={controller.numericDrafts}
          setDefaultRisk={controller.setDefaultRisk}
          updateNumericDraft={controller.updateNumericDraft}
        />
      ) : null}
      {activeSection === "data" ? (
        <SettingsDataPanel
          diagnostics={controller.diagnostics}
          diagnosticsError={controller.diagnosticsError}
          openMarketData={() => onOpenMarketData?.()}
          refreshDataStatus={() => {
            void controller.refreshRuntimeStatus();
            void controller.refreshDiagnostics(false);
          }}
          runtimeStatus={controller.runtimeStatus}
          runtimeStatusError={controller.runtimeStatusError}
          runtimeStatusLoading={controller.runtimeStatusLoading}
          setInspector={controller.setInspector}
        />
      ) : null}
      {activeSection === "diagnostics" ? (
        <SettingsDiagnosticsPanel
          busyAction={controller.busyAction}
          diagnostics={controller.diagnostics}
          diagnosticsError={controller.diagnosticsError}
          exportDiagnostics={controller.exportDiagnostics}
          isRefreshingDiagnostics={controller.refreshingDiagnostics}
          openLogs={controller.openLogs}
          refreshDiagnostics={controller.refreshDiagnostics}
          setInspector={controller.setInspector}
        />
      ) : null}
      {activeSection === "guide" ? (
        <SettingsGuidePanel
          diagnostics={controller.diagnostics}
          onNavigateMode={onNavigateMode}
          onSelectSection={onSelectSection}
          settings={settings}
        />
      ) : null}
      {activeSection === "about" ? <SettingsAboutPanel /> : null}
      <SettingsPageModals
        busyAction={controller.busyAction}
        confirmation={controller.confirmation}
        copy={controller.copy}
        inspector={controller.inspector}
        onConfirm={(action) => void (action === "clear-key" ? controller.modelAction("clear") : controller.reset())}
        rulesOpen={controller.rulesOpen}
        setConfirmation={controller.setConfirmation}
        setInspector={controller.setInspector}
        setRulesOpen={controller.setRulesOpen}
        systemLogs={controller.systemLogs}
      />
      {/* 动作成功/失败已由全局通知承担；这里只留数值纠正这种页内状态，
          不再和 toast 各说一遍。通知存事实，句子在这里按当前界面语言组装。 */}
      {controller.correctionNotice && controller.confirmation === null ? (
        <p className="settings-correction-notice" role="status">
          {formatCorrectionNotice(controller.correctionNotice, t)}
        </p>
      ) : null}
    </div>
  );
});
