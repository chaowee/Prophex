import { useCallback, useEffect, useState } from "react";

import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { loadMigrations, type MigrationsStatusResponse } from "@/ui/domains/settings/settings-client";

/**
 * `/api/v1/system/migrations` 的一次读取：当前版本、数据架构与最近迁移都从这里来。
 *
 * 关于页与诊断页各挂一份（两页不会同时挂载）：关于页读 `app_version`，诊断页读
 * `schema_version` / `last_migrated_at`——同一次端点，各自只展示自己那一半事实。
 * 失败时保留"没读到"这个结论与重试入口，不编版本号。
 */
export function useMigrationsStatus() {
  const [migrations, setMigrations] = useState<MigrationsStatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ErrorFact | null>(null);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    loadMigrations({ signal: controller.signal })
      .then((next) => {
        if (!controller.signal.aborted) setMigrations(next);
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) setError(gatewayErrorFact(cause, "版本"));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [revision]);

  const reload = useCallback(() => setRevision((current) => current + 1), []);

  return { migrations, loading, error, reload };
}
