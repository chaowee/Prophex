import type { ReactNode } from "react";

import { NotificationProvider } from "./notification-context";
import { NotificationViewport } from "./NotificationViewport";

export function NotificationTestWrapper({ children }: { children: ReactNode }) {
  return (
    <NotificationProvider>
      <NotificationViewport />
      {children}
    </NotificationProvider>
  );
}
