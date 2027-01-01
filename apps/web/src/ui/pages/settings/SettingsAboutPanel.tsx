import { useEffect, useRef, useState } from "react";
import { ChevronRight, ExternalLink, Star } from "lucide-react";

import { formatErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { PROJECT_GITHUB_URL, PROJECT_ISSUES_URL, PROJECT_RELEASES_URL } from "@/ui/lib/project-links";
import { Button } from "@/ui/primitives/button/Button";
import { Modal } from "@/ui/primitives/modal/Modal";
import { PRODUCT_INTRO, RELEASE_NOTES, SPONSOR_BSC_ADDRESS } from "./about-content";
import { SettingsActionRow } from "./SettingsActionRow";
import { useMigrationsStatus } from "./use-migrations-status";

/** 一条收款通道：码图是本地资产（`public/sponsor/`），标题/说明/alt 都是 zh 文案键。 */
type SponsorChannel = {
  id: string;
  src: string;
  title: string;
  note: string;
  alt: string;
};

const SPONSOR_CHANNELS: readonly SponsorChannel[] = [
  {
    id: "binance-pay",
    src: "/sponsor/binance-pay.png",
    title: "币安 Pay",
    note: "Binance App 扫一扫，站内转账。",
    alt: "币安 Pay 收款码",
  },
  {
    id: "bsc",
    src: "/sponsor/bsc-bep20.png",
    title: "链上转账：USDT / ETH / BNB / BTC",
    note: "仅限 BNB Smart Chain (BEP20) 网络，转错网络无法退回。",
    alt: "BNB Smart Chain (BEP20) 收款码",
  },
  {
    id: "wechat",
    src: "/sponsor/wechat.png",
    title: "微信",
    note: "微信扫码转账。",
    alt: "微信收款码",
  },
];

type CopyState = "idle" | "copied" | "failed";

type ReleaseNote = (typeof RELEASE_NOTES)[number];

/** 一条版本说明：版本 pill、摘要与按类分组的事实条目。 */
function ReleaseNoteEntry({ entry, current }: { entry: ReleaseNote; current: boolean }) {
  const t = useT();
  return (
    <section className="settings-release-notes__entry">
      <div className="settings-release-notes__meta">
        {entry.date !== null ? <span className="settings-release-notes__date">{entry.date}</span> : null}
        <span className="settings-release-notes__version">
          {`v${entry.version}`}
          {current ? <span className="settings-release-notes__current">{t("当前")}</span> : null}
        </span>
      </div>
      <div className="settings-release-notes__body">
        <p className="settings-release-notes__summary">{t(entry.summary)}</p>
        {entry.groups.map((group) => (
          <section key={group.label} className="settings-release-notes__group">
            <h4>{t(group.label)}</h4>
            <ul>
              {group.items.map((line) => (
                <li key={line}>{t(line)}</li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </section>
  );
}

/** 设置页「关于」：产品介绍、版本迭代说明与赞助。只读。zh 文案在渲染点过 t()。 */
export function SettingsAboutPanel() {
  const { migrations, loading, error, reload } = useMigrationsStatus();
  const t = useT();
  const currentVersion = migrations?.app_version ?? null;
  const currentEntry =
    currentVersion !== null ? (RELEASE_NOTES.find((entry) => entry.version === currentVersion) ?? null) : null;
  // 当前版本展开，其余版本收进一个折叠区：每加一个版本只多一行，不会把赞助二维码一路推下去。
  // 版本号读不到时没有「当前」可锚定，全部按历史版本收起，避免加载完成时整页先展开再收起。
  const historyEntries = RELEASE_NOTES.filter((entry) => entry !== currentEntry);
  // 点击码图放大成灯箱；地址复制给两秒反馈，失败也要说出来——按钮不许点了没反应。
  const [zoomedId, setZoomedId] = useState<string | null>(null);
  const [copyState, setCopyState] = useState<CopyState>("idle");
  const copyTimer = useRef<number | null>(null);
  useEffect(
    () => () => {
      if (copyTimer.current !== null) window.clearTimeout(copyTimer.current);
    },
    [],
  );

  async function copyAddress() {
    try {
      await navigator.clipboard.writeText(SPONSOR_BSC_ADDRESS);
      setCopyState("copied");
    } catch {
      setCopyState("failed");
    }
    if (copyTimer.current !== null) window.clearTimeout(copyTimer.current);
    copyTimer.current = window.setTimeout(() => setCopyState("idle"), 2000);
  }

  const zoomed = SPONSOR_CHANNELS.find((channel) => channel.id === zoomedId) ?? null;

  return (
    <div className="system-tools-page">
      <section className="system-panel">
        <div className="system-panel__head">
          <div>
            <h3>{t("关于 Prophex")}</h3>
          </div>
        </div>
        <div className="settings-action-list settings-action-list--tools">
          <div className="settings-prose">
            {PRODUCT_INTRO.map((line) => (
              <p key={line} className="m-0 type-body-md text-text-secondary">
                {t(line)}
              </p>
            ))}
          </div>
          <SettingsActionRow
            action={
              <div className="settings-about-links">
                <a
                  className="settings-external-cta settings-external-cta--primary"
                  href={PROJECT_GITHUB_URL}
                  target="_blank"
                  rel="noreferrer noopener"
                  data-testid="about-github-star-link"
                >
                  <Star size={13} strokeWidth={1.9} aria-hidden="true" />
                  <span>{t("在 GitHub 点 Star")}</span>
                  <ExternalLink size={11} strokeWidth={1.9} aria-hidden="true" />
                </a>
                <a
                  className="settings-external-cta"
                  href={PROJECT_ISSUES_URL}
                  target="_blank"
                  rel="noreferrer noopener"
                >
                  <span>{t("问题反馈")}</span>
                </a>
                <a
                  className="settings-external-cta"
                  href={PROJECT_RELEASES_URL}
                  target="_blank"
                  rel="noreferrer noopener"
                >
                  <span>{t("版本下载")}</span>
                </a>
              </div>
            }
            description={t("若 Prophex 帮到了你的看盘与复盘，欢迎去仓库点一颗 Star 支持开源迭代。")}
            title={t("开源仓库")}
          />
        </div>
      </section>

      <section className="system-panel">
        <div className="system-panel__head">
          <div>
            <h3>{t("版本迭代说明")}</h3>
          </div>
        </div>
        <div className="settings-action-list settings-action-list--tools">
          <SettingsActionRow
            action={
              migrations ? (
                <span className="type-data-md">{migrations.app_version}</span>
              ) : loading ? null : (
                <Button size="compact" variant="quiet" onClick={reload}>
                  {t("重试")}
                </Button>
              )
            }
            description={
              migrations
                ? undefined
                : loading
                  ? t("正在读取版本…")
                  : error
                    ? t("这次没读到版本：{detail}", { detail: formatErrorFact(error) })
                    : t("这次没读到版本。")
            }
            title={t("当前版本")}
          />
          <div className="settings-release-notes">
            {currentEntry !== null ? <ReleaseNoteEntry entry={currentEntry} current /> : null}
            {!loading && currentVersion !== null && currentEntry === null ? (
              <p className="settings-release-notes__missing">{t("这个版本还没有更新说明。")}</p>
            ) : null}
          </div>
          {historyEntries.length > 0 ? (
            <details className="settings-release-notes__history settings-collapse">
              <summary className="settings-release-notes__history-summary">
                <span>{t("历史版本（{count}）", { count: historyEntries.length })}</span>
                {/* summary 设为 flex 后原生三角消失，指示符必须真实存在（AGENTS §6）。 */}
                <ChevronRight size={12} strokeWidth={2} aria-hidden className="settings-collapse__chevron" />
              </summary>
              <div className="settings-release-notes settings-release-notes--history">
                {historyEntries.map((entry) => (
                  <ReleaseNoteEntry key={entry.version} entry={entry} current={false} />
                ))}
              </div>
            </details>
          ) : null}
        </div>
      </section>

      <section className="system-panel">
        <div className="system-panel__head">
          <div>
            <h3>{t("赞助")}</h3>
          </div>
        </div>
        <div className="settings-action-list settings-action-list--tools">
          <div className="settings-prose">
            <p className="m-0 type-body-md text-text-primary">{t("你的赞助，会让下一次迭代来得更快。")}</p>
            <p className="m-0 type-body-md text-text-secondary">{t("赞助不影响任何功能，Apache-2.0 许可照旧。")}</p>
          </div>
          <div className="settings-sponsor">
            {SPONSOR_CHANNELS.map((channel) => (
              <article key={channel.id} className="settings-sponsor__card">
                <button type="button" className="settings-sponsor__qr" onClick={() => setZoomedId(channel.id)}>
                  <img src={channel.src} alt={t(channel.alt)} loading="lazy" />
                </button>
                <h4 className="m-0 settings-sponsor__title">{t(channel.title)}</h4>
                <p className="m-0 settings-sponsor__note">{t(channel.note)}</p>
                {channel.id === "bsc" ? (
                  <div className="settings-sponsor__address">
                    <code className="settings-sponsor__address-text">{SPONSOR_BSC_ADDRESS}</code>
                    <Button size="compact" variant="quiet" onClick={copyAddress}>
                      {copyState === "copied" ? t("已复制") : copyState === "failed" ? t("复制失败") : t("复制地址")}
                    </Button>
                  </div>
                ) : null}
              </article>
            ))}
          </div>
        </div>
      </section>

      <Modal
        open={zoomed !== null}
        onOpenChange={(open) => {
          if (!open) setZoomedId(null);
        }}
        title={zoomed ? t(zoomed.title) : ""}
        width="media"
        bodyFlush
      >
        {zoomed ? <img src={zoomed.src} alt={t(zoomed.alt)} className="settings-sponsor__zoom" /> : null}
      </Modal>
    </div>
  );
}
