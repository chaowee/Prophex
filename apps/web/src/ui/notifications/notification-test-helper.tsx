import type { ReactElement } from "react";
import { render, type RenderOptions } from "@testing-library/react";

import { NotificationTestWrapper } from "./notification-test-wrapper";

export function renderWithNotifications(ui: ReactElement, options?: Omit<RenderOptions, "wrapper">) {
  return render(ui, { wrapper: NotificationTestWrapper, ...options });
}
