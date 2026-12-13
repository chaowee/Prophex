import React from "react";
import ReactDOM from "react-dom/client";
import { App } from "@/app/app";
import { ErrorBoundary } from "@/app/error-boundary";
import { ensureEnCopyLoaded } from "@/ui/lib/i18n/ui-language";
import { logger } from "@/ui/lib/logger";
import { getInitialUiLanguage } from "@/ui/lib/runtime-config";
import "@/styles/fonts.css";
import "@fontsource-variable/noto-sans-sc/wght.css";
import "@/app/globals.css";

const SECRET_PATTERNS: { re: RegExp; replacement: string }[] = [
  { re: /(sk-[A-Za-z0-9_-]{6,})/g, replacement: "[REDACTED_KEY]" },
  { re: /("?(?:api[_-]?key|token|authorization|secret)"?\s*[:=]\s*")[^" ]{6,}(")/gi, replacement: "$1[REDACTED]$2" },
];

function redact(value: string): string {
  let out = value;
  for (const { re, replacement } of SECRET_PATTERNS) {
    out = out.replace(re, replacement);
  }
  return out;
}

window.addEventListener("unhandledrejection", (event: PromiseRejectionEvent) => {
  logger.error("Unhandled promise rejection", {
    reason: redact(event.reason instanceof Error ? event.reason.message : String(event.reason)),
  });
});

window.addEventListener("error", (event: ErrorEvent) => {
  logger.error("Uncaught error", {
    message: redact(event.message),
    filename: event.filename,
    lineno: event.lineno,
    colno: event.colno,
  });
});

async function bootstrap(): Promise<void> {
  const initialLanguage = getInitialUiLanguage();
  document.documentElement.lang = initialLanguage;
  if (initialLanguage === "en-US") {
    try {
      await ensureEnCopyLoaded();
    } catch (error: unknown) {
      logger.error("Failed to preload en-copy bundle during bootstrap", {
        error: redact(error instanceof Error ? error.message : String(error)),
      });
    }
  }
  ReactDOM.createRoot(document.getElementById("root")!).render(
    <React.StrictMode>
      <ErrorBoundary>
        <App />
      </ErrorBoundary>
    </React.StrictMode>,
  );
}

void bootstrap();
