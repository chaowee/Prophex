import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { useLayoutEffect, useRef, type PropsWithChildren, type ReactNode, type Ref, type RefObject } from "react";
import { useT } from "@/ui/lib/i18n/ui-language";
import { IconButton } from "@/ui/primitives/icon-button";
import { cn } from "@/ui/utils";

interface ModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  /**
   * 标题栏与正文之间的全宽槽：放页签条这类属于浮层 chrome 的内容。
   * 它不参与 body 的内距/滚动，退场时与标题、页脚一起冻结。
   */
  subheader?: ReactNode;
  footer?: ReactNode;
  contentClassName?: string;
  bodyClassName?: string;
  /** 正文去内距：灯箱这类"内容自己贴边"的浮层用。 */
  bodyFlush?: boolean;
  /**
   * 正文是否由 Modal 自己滚动（默认 true）。需要"内部某一块单独滚、body 不滚"的浮层
   * （例如技术输入的数据核对表）传 false；默认路径不变，其他浮层照旧。
   */
  bodyScrollable?: boolean;
  /**
   * 内容节点的 ref：技术输入弹窗要按当前页签的内容高度做过渡，
   * 由调用点测 header/subheader/body/footer 的几何，不把动画逻辑塞进 Modal。
   */
  contentRef?: Ref<HTMLDivElement>;
  /**
   * 打开后默认聚焦的元素。确认框必须把焦点放在「取消」而不是右上角关闭键或危险按钮；
   * 不传则保持 Radix 的默认行为。
   */
  initialFocusRef?: RefObject<HTMLElement | null>;
  /** 关闭后归还焦点的元素；目标已被删除时由 `onAfterClose` 决定兜底落点。 */
  returnFocusRef?: RefObject<HTMLElement | null>;
  onAfterClose?: () => void;
  /** 请求在飞时关闭键真的不可用（disabled），不是"点了没反应"。 */
  closeDisabled?: boolean;
  /** 为 false 时 Escape/点遮罩不许关闭；内部行内确认/删除中用它。 */
  dismissible?: boolean;
  /**
   * 宽度档：默认 760px。内容短的浮层用 `narrow`（620px）；灯箱用 `media`
   * （按内容宽度、上限 1120px）——浮层宽于内容时，分区标题行的两端分列会把「标签」与「动作」
   * 之间撑出几百像素的空，那正是"两个词隔着一整张卡"的观感。
   */
  width?: "default" | "narrow" | "media";
}

const MODAL_WIDTH = {
  default: "w-[min(760px,calc(100vw-64px))]",
  narrow: "w-[min(620px,calc(100vw-64px))]",
  media: "w-fit max-w-[min(1120px,calc(100vw-64px))]",
} as const;

/** 退场帧必须保住的全部东西：内容、页脚，以及决定盒子形状的档位。 */
type ModalFrame = {
  title: string;
  description?: string;
  subheader?: ReactNode;
  footer?: ReactNode;
  contentClassName?: string;
  bodyClassName?: string;
  bodyFlush: boolean;
  bodyScrollable: boolean;
  width: NonNullable<ModalProps["width"]>;
  closeDisabled: boolean;
  dismissible: boolean;
  children: ReactNode;
};

export function Modal({
  open,
  onOpenChange,
  title,
  description,
  subheader,
  footer,
  contentClassName,
  bodyClassName,
  bodyFlush = false,
  bodyScrollable = true,
  width = "default",
  contentRef,
  initialFocusRef,
  returnFocusRef,
  onAfterClose,
  closeDisabled = false,
  dismissible = true,
  children,
}: PropsWithChildren<ModalProps>) {
  const t = useT();
  // 退场帧冻结：Radix 会把 Dialog.Content 留到 modal-sink 播完（160ms），而调用点几乎都在
  // onOpenChange(false) 里同步清空驱动内容的状态（设置页的 inspector 就是这样）。若照常渲染，
  // 退场这帧会是一张已被清空的框：标题换成兜底文案、正文消失、盒高瞬间塌陷。**退场期间必须
  // 停在最后一帧**——缓存最近一次 open 渲染的整帧，关闭时继续渲染它，直到 Radix 卸载。
  // 用 layout effect 写入而不是在 render 里改 ref：并发渲染下后者可能缓存一帧从未提交的内容。
  const liveFrame: ModalFrame = {
    title,
    description,
    subheader,
    footer,
    contentClassName,
    bodyClassName,
    bodyFlush,
    bodyScrollable,
    width,
    closeDisabled,
    dismissible,
    children,
  };
  const lastOpenFrame = useRef(liveFrame);
  const triggerElementRef = useRef<HTMLElement | null>(null);
  // 不写依赖数组：每次渲染都要把最近一帧记下来（内容本身可能来自新的闭包）。
  useLayoutEffect(() => {
    if (open) lastOpenFrame.current = liveFrame;
  });
  useLayoutEffect(() => {
    if (!open) return;
    triggerElementRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  }, [open]);
  const frame = open ? liveFrame : lastOpenFrame.current;
  const canDismiss = frame.dismissible && !frame.closeDisabled;

  return (
    <Dialog.Root
      open={open}
      onOpenChange={(next) => {
        if (!next && !canDismiss) return;
        onOpenChange(next);
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-[var(--surface-backdrop)] backdrop-blur-[2px] data-[state=open]:animate-[veil-in_var(--motion-duration-veilIn)_var(--motion-easing-veilIn)_both] data-[state=closed]:animate-[veil-out_var(--motion-duration-linger)_var(--motion-easing-exit)_both]" />
        <Dialog.Content
          ref={contentRef}
          {...(frame.description ? {} : { "aria-describedby": undefined })}
          onOpenAutoFocus={(event) => {
            if (!initialFocusRef?.current) return;
            event.preventDefault();
            initialFocusRef.current.focus();
          }}
          onCloseAutoFocus={(event) => {
            const fallbackTrigger = triggerElementRef.current;
            triggerElementRef.current = null;
            if (returnFocusRef?.current?.isConnected) {
              event.preventDefault();
              returnFocusRef.current.focus();
            } else if (onAfterClose) {
              event.preventDefault();
            } else if (fallbackTrigger?.isConnected && fallbackTrigger !== document.body) {
              event.preventDefault();
              fallbackTrigger.focus();
            }
            onAfterClose?.();
          }}
          onEscapeKeyDown={(event) => {
            if (!canDismiss) event.preventDefault();
          }}
          onInteractOutside={(event) => {
            const target = event.target;
            if (!canDismiss || (target instanceof Element && target.closest(".notification-viewport") !== null)) {
              event.preventDefault();
            }
          }}
          className={cn(
            `fixed left-1/2 top-1/2 z-50 grid ${MODAL_WIDTH[frame.width]} max-h-[calc(100dvh-48px)] -translate-x-1/2 -translate-y-1/2 ${
              frame.subheader ? "grid-rows-[auto_auto_minmax(0,1fr)_auto]" : "grid-rows-[auto_minmax(0,1fr)_auto]"
            } overflow-hidden rounded-xl border border-[var(--surface-border)] bg-[var(--color-popover)] shadow-[var(--shadow-lg)] outline-none data-[state=closed]:pointer-events-none data-[state=open]:animate-[modal-in_var(--motion-duration-shape)_var(--motion-easing-shape)_both] data-[state=closed]:animate-[modal-sink_var(--motion-duration-linger)_var(--motion-easing-exit)_both]`,
            frame.contentClassName,
          )}
        >
          <div className="flex items-start justify-between gap-5 border-b border-[var(--surface-border)] bg-[var(--surface-page)] px-7 py-5">
            <div className="min-w-0 space-y-1">
              <Dialog.Title className="type-title-lg text-text-primary">{frame.title}</Dialog.Title>
              {frame.description ? (
                <Dialog.Description className="type-body-md text-text-secondary">
                  {frame.description}
                </Dialog.Description>
              ) : null}
            </div>
            <Dialog.Close asChild disabled={frame.closeDisabled}>
              <IconButton
                icon={<X strokeWidth={2} />}
                label={t("关闭")}
                size="modal"
                variant="subtle"
                disabled={frame.closeDisabled}
              />
            </Dialog.Close>
          </div>
          {frame.subheader ? (
            <div className="border-b border-[var(--surface-border)] bg-[var(--surface-page)] px-7 py-2">
              {frame.subheader}
            </div>
          ) : null}
          {/* 正文上下 20px（`py-5`）：头/脚两条带也是 20px，三条带同呼吸。`py-6` 会被
              spacing 重映射压成 6px，正文会几乎贴着上下两条带。 */}
          <div
            className={cn(
              "grid min-h-0 content-start gap-5",
              frame.bodyFlush ? "p-0" : "px-7 py-5",
              frame.bodyScrollable ? "overflow-y-auto" : "overflow-hidden",
              frame.bodyClassName,
            )}
          >
            {frame.children}
          </div>
          {frame.footer ? (
            <div className="flex items-center justify-end gap-3 border-t border-[var(--surface-border)] bg-[var(--surface-page)] px-7 py-5">
              {frame.footer}
            </div>
          ) : null}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
