import { notifyAlertStreamOpened, notifyLiveAlertTriggered, setAlertStreamStatus } from "@/ui/lib/alerts-client";
import { useAlertEventTransport } from "@/ui/streams/use-alert-event-stream";

/** 把独立提醒事件通道的触发帧同步进提醒缓存并驱动通知。 */
export function AlertStreamBridge() {
  useAlertEventTransport(notifyLiveAlertTriggered, {
    onStatusChange: setAlertStreamStatus,
    onOpen: notifyAlertStreamOpened,
  });
  return null;
}
