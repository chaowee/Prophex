import { formatErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { formatTimestampOrDash } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button/Button";
import { SettingsActionRow } from "./SettingsActionRow";
import { useMigrationsStatus } from "./use-migrations-status";

/**
 * 诊断页的「数据架构与迁移」：只列两件不在诊断摘要里的事实。
 *
 * 迁移**状态**已经由诊断摘要的「数据库迁移」检查项承担，这里不再重复一遍——同一件事
 * 在同一个页面上说两遍，改一处就会漂一处。
 */
export function SettingsVersionSection() {
  const { migrations, loading, error, reload } = useMigrationsStatus();
  const t = useT();

  return (
    <section className="system-panel">
      <div className="system-panel__head">
        <div>
          <h3>{t("数据架构与迁移")}</h3>
        </div>
      </div>
      <div className="settings-action-list settings-action-list--tools">
        {migrations ? (
          <>
            <SettingsActionRow
              action={<span className="type-data-md">{`v${migrations.schema_version}`}</span>}
              title={t("数据架构")}
            />
            <SettingsActionRow
              action={<span className="type-data-md">{formatTimestampOrDash(migrations.last_migrated_at)}</span>}
              title={t("最近迁移")}
            />
          </>
        ) : loading ? (
          <SettingsActionRow action={null} description={t("正在读取数据架构…")} title={t("版本信息")} />
        ) : (
          <SettingsActionRow
            action={
              <Button size="compact" variant="quiet" onClick={reload}>
                {t("重试")}
              </Button>
            }
            description={
              error ? t("这次没读到版本：{detail}", { detail: formatErrorFact(error) }) : t("这次没读到版本。")
            }
            title={t("版本信息")}
          />
        )}
      </div>
    </section>
  );
}
