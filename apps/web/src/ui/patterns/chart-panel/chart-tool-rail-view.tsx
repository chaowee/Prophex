import { Magnet, Pin } from "lucide-react";
import { useLayoutEffect, useRef, useState, type ReactNode } from "react";

import { joinList, useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { OverlayPresence } from "@/ui/primitives/overlay-presence/OverlayPresence";

import { chartToolLabel } from "./chart-labels";
import type { ChartMagnetMode, ChartToolDrawerId } from "./chart-layers-hidden";
import type { ChartTool } from "./chart-panel-view-types";
import { TOOL_ICONS, TOOL_RAIL, toolRailDrawerActive, toolRailFaceIcon } from "./chart-tool-rail";
import { useChartPopoverDismiss } from "./use-chart-popover-dismiss";
import { CHART_TOOL_SHORTCUTS } from "./use-chart-shortcuts";

const SHORTCUT_BY_TOOL: Readonly<Record<string, string>> = Object.fromEntries(
  Object.entries(CHART_TOOL_SHORTCUTS).map(([key, tool]) => [tool, key.toUpperCase()]),
);

export function ToolRail({
  activeTool,
  magnetMode,
  onToggleMagnet,
  lockDrawing,
  onToggleLockDrawing,
  rememberedDrawerTools,
  onCreate,
}: {
  activeTool: ChartTool | null;
  magnetMode: ChartMagnetMode;
  onToggleMagnet: () => void;
  lockDrawing: boolean;
  onToggleLockDrawing: () => void;
  rememberedDrawerTools: Partial<Record<ChartToolDrawerId, ChartTool>>;
  onCreate: (tool: ChartTool) => void;
}) {
  const t = useT();
  const language = useUiLanguage();
  const [openDrawer, setOpenDrawer] = useState<string | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const flyoutRef = useRef<HTMLDivElement | null>(null);
  const [flyoutTop, setFlyoutTop] = useState(0);
  const openEntry = TOOL_RAIL.find(({ entry }) => entry.type === "drawer" && entry.id === openDrawer)?.entry;
  const openDrawerEntry = openEntry?.type === "drawer" ? openEntry : undefined;

  useChartPopoverDismiss({
    panelRef: flyoutRef,
    triggerRef,
    enabled: Boolean(openDrawer),
    onDismiss: (reason) => {
      setOpenDrawer(null);
      if (reason === "escape") triggerRef.current?.focus();
    },
  });

  useLayoutEffect(() => {
    if (!openDrawer) return;
    const update = () => {
      const button = triggerRef.current?.getBoundingClientRect();
      const host = triggerRef.current?.closest(".chart-panel__workarea")?.getBoundingClientRect();
      if (!button || !host) return;
      setFlyoutTop(button.top - host.top);
    };
    update();
    window.addEventListener("scroll", update, true);
    window.addEventListener("resize", update);
    return () => {
      window.removeEventListener("scroll", update, true);
      window.removeEventListener("resize", update);
    };
  }, [openDrawer]);

  return (
    <>
      <nav className="chart-panel__tool-rail" aria-label={t("主观交易绘图工具")}>
        <span className="chart-panel__tool-group-start" title={t("绘制辅助")}>
          <button
            type="button"
            aria-label={t("OHLC 磁吸")}
            aria-pressed={magnetMode === "weak_magnet"}
            title={t("OHLC 磁吸：靠近 K 线开高低收自动吸附（绘制中按住 Ctrl 临时反向切换）")}
            onClick={onToggleMagnet}
          >
            <Magnet size={15} strokeWidth={1.7} />
          </button>
        </span>
        <span>
          <button
            type="button"
            aria-label={t("连续绘制")}
            aria-pressed={lockDrawing}
            title={t("连续绘制锁：画完自动继续同工具下一笔（右键或 Esc 退出）")}
            onClick={onToggleLockDrawing}
          >
            <Pin size={15} strokeWidth={1.7} />
          </button>
        </span>
        {TOOL_RAIL.map(({ group, entry }, index) => {
          const startsGroup = index === 0 || TOOL_RAIL[index - 1]!.group !== group;
          const wrapper = (children: ReactNode) => (
            <span
              key={entry.id}
              className={startsGroup ? "chart-panel__tool-group-start" : ""}
              title={startsGroup ? t(group) : undefined}
            >
              {children}
            </span>
          );
          if (entry.type === "tool") {
            const label = chartToolLabel(entry.id);
            const Icon = TOOL_ICONS[entry.id];
            const shortcut = SHORTCUT_BY_TOOL[entry.id];
            return wrapper(
              <button
                type="button"
                className={activeTool === entry.id ? "is-active" : ""}
                aria-label={t("绘制{tool}", { tool: label })}
                aria-keyshortcuts={shortcut}
                aria-pressed={activeTool === entry.id}
                title={t("绘制{tool}{shortcut}", {
                  tool: label,
                  shortcut: shortcut ? t("（{shortcut}）", { shortcut }) : "",
                })}
                onClick={() => onCreate(entry.id)}
              >
                <Icon size={16} strokeWidth={1.7} />
              </button>,
            );
          }
          const Icon = toolRailFaceIcon(entry, activeTool, rememberedDrawerTools);
          const open = openDrawer === entry.id;
          return wrapper(
            <button
              type="button"
              ref={open ? triggerRef : undefined}
              className="chart-panel__tool-drawer-trigger"
              aria-expanded={open}
              aria-haspopup="true"
              aria-pressed={toolRailDrawerActive(entry, activeTool)}
              aria-label={t(entry.label)}
              title={t("{label}（点击展开：{tools}）", {
                label: t(entry.label),
                tools: joinList(
                  language,
                  entry.tools.map((id) => chartToolLabel(id)),
                ),
              })}
              onClick={() => setOpenDrawer(open ? null : entry.id)}
              onKeyDown={(event) => {
                if (!open) return;
                if (event.key === "ArrowRight" || event.key === "ArrowDown") {
                  event.preventDefault();
                  flyoutRef.current?.querySelector<HTMLButtonElement>("button")?.focus();
                }
              }}
            >
              <Icon size={16} strokeWidth={1.7} />
            </button>,
          );
        })}
      </nav>
      <OverlayPresence open={openDrawerEntry !== undefined}>
        {openDrawerEntry ? (
          <div
            aria-label={t(openDrawerEntry.label)}
            className="chart-panel__tool-flyout"
            data-chart-popover=""
            data-overlay-surface=""
            ref={flyoutRef}
            role="group"
            style={{ top: flyoutTop }}
            tabIndex={-1}
          >
            {openDrawerEntry.tools.map((id) => {
              const Icon = TOOL_ICONS[id];
              const label = chartToolLabel(id);
              const shortcut = SHORTCUT_BY_TOOL[id];
              return (
                <button
                  type="button"
                  key={id}
                  aria-label={t("绘制{tool}", { tool: label })}
                  aria-pressed={activeTool === id}
                  title={t("绘制{tool}{shortcut}", {
                    tool: label,
                    shortcut: shortcut ? t("（{shortcut}）", { shortcut }) : "",
                  })}
                  onClick={() => {
                    onCreate(id);
                    setOpenDrawer(null);
                  }}
                  onKeyDown={(event) => {
                    const buttons = Array.from(flyoutRef.current?.querySelectorAll<HTMLButtonElement>("button") ?? []);
                    if (buttons.length === 0) return;
                    const currentIndex = buttons.indexOf(event.currentTarget);
                    if (event.key === "ArrowDown") {
                      event.preventDefault();
                      buttons[(currentIndex + 1) % buttons.length]?.focus();
                    } else if (event.key === "ArrowUp") {
                      event.preventDefault();
                      buttons[(currentIndex - 1 + buttons.length) % buttons.length]?.focus();
                    } else if (event.key === "Home") {
                      event.preventDefault();
                      buttons[0]?.focus();
                    } else if (event.key === "End") {
                      event.preventDefault();
                      buttons[buttons.length - 1]?.focus();
                    }
                  }}
                >
                  <Icon size={16} strokeWidth={1.7} />
                  <span className="chart-panel__tool-flyout-label type-label-md">{label}</span>
                </button>
              );
            })}
          </div>
        ) : null}
      </OverlayPresence>
    </>
  );
}
