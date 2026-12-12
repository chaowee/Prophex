import { useState } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";
import { Modal } from "@/ui/primitives/modal/Modal";
import { Textarea } from "@/ui/primitives/textarea/Textarea";

export interface ResearchExternalAiModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  importing: boolean;
  snapshotDir: string | null;
  onCopyBundle: () => void;
  onImport: (rawJson: string, activateAnchor: boolean) => Promise<boolean>;
}

export function ResearchExternalAiModal({
  open,
  onOpenChange,
  importing,
  snapshotDir,
  onCopyBundle,
  onImport,
}: ResearchExternalAiModalProps) {
  const t = useT();
  const [rawJson, setRawJson] = useState("");
  const [activateAnchor, setActivateAnchor] = useState(false);

  const handleSubmit = async () => {
    if (!rawJson.trim() || importing) return;
    const ok = await onImport(rawJson, activateAnchor);
    if (ok) {
      setRawJson("");
      setActivateAnchor(false);
      onOpenChange(false);
    }
  };

  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      closeDisabled={importing}
      dismissible={!importing}
      title={t("导入外部 SOTA 研报与战略基线")}
      description={t("可将 Antigravity、Claude、Gemini Pro 等外部模型基于本机事实包生成的结构化 JSON 导回 Prophex。")}
      width="default"
      footer={
        <div className="research-import-modal__footer">
          <Button size="compact" variant="quiet" disabled={importing} onClick={onCopyBundle}>
            {t("先复制最新事实包")}
          </Button>
          <div className="research-import-modal__footer-right">
            <Button size="compact" variant="quiet" disabled={importing} onClick={() => onOpenChange(false)}>
              {t("取消")}
            </Button>
            <Button
              size="compact"
              variant="solid"
              disabled={importing || !rawJson.trim()}
              onClick={() => void handleSubmit()}
            >
              {importing ? t("正在校验导入…") : t("校验并导入")}
            </Button>
          </div>
        </div>
      }
    >
      <div className="research-import-modal__body">
        {snapshotDir ? (
          <p className="research-import-modal__path">{t("本地免密钥事实快照目录：{dir}", { dir: snapshotDir })}</p>
        ) : null}
        <label className="research-import-modal__label">
          <span>{t("粘贴外部 SOTA 返回的 JSON")}</span>
          <Textarea
            rows={12}
            value={rawJson}
            onChange={(event) => setRawJson(event.target.value)}
            placeholder={t("粘贴包含 title、executive_summary、sections 与可选 anchor 的 JSON 对象…")}
            aria-label={t("外部研报 JSON 输入")}
          />
        </label>
        <label className="research-import-modal__check">
          <input
            type="checkbox"
            checked={activateAnchor}
            onChange={(event) => setActivateAnchor(event.target.checked)}
          />
          <span>{t("导入后立即激活其中的战略基线卡（仍接受机械失效红线校验）")}</span>
        </label>
      </div>
    </Modal>
  );
}
