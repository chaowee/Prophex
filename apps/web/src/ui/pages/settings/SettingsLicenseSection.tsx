import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button/Button";
import { SettingsActionRow } from "./SettingsActionRow";
import { INSPECTORS, type InspectorContent } from "./settings-page-utils";

type Props = {
  setInspector: (content: InspectorContent | null) => void;
};

/**
 * 诊断页的「许可与责任边界」：两条只读声明。
 *
 * 许可与第三方声明合成**一行**：旧关于页把它们拆成两行，其中「许可」那行写着
 * "完整文本可在「查看说明」中阅读"却没有按钮——一条指不到动作的指令。
 */
export function SettingsLicenseSection({ setInspector }: Props) {
  const t = useT();
  return (
    <section className="system-panel">
      <div className="system-panel__head">
        <div>
          <h3>{t("许可与责任边界")}</h3>
        </div>
      </div>
      <div className="settings-action-list settings-action-list--tools">
        <SettingsActionRow
          action={
            <Button size="compact" variant="quiet" onClick={() => setInspector(INSPECTORS.license)}>
              {t("查看说明")}
            </Button>
          }
          description="Apache-2.0"
          title={t("许可与第三方声明")}
        />
        <SettingsActionRow
          action={
            <Button size="compact" variant="quiet" onClick={() => setInspector(INSPECTORS.disclaimer)}>
              {t("查看说明")}
            </Button>
          }
          title={t("免责声明")}
        />
      </div>
    </section>
  );
}
