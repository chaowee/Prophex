import { getLogLevel, type RuntimeLogLevel } from "@/ui/lib/runtime-config";

type LogLevel = RuntimeLogLevel;

interface LogEntry {
  module: string;
  level: LogLevel;
  message: string;
  timestamp: string;
  data?: Record<string, unknown>;
}

const LEVEL_ORDER: Record<LogLevel, number> = { debug: 0, info: 1, warn: 2, error: 3 };

function formatEntry(entry: LogEntry): string {
  const parts = [`[${entry.timestamp}]`, `[${entry.level.toUpperCase()}]`, `[${entry.module}]`, entry.message];
  if (entry.data) {
    parts.push(JSON.stringify(entry.data));
  }
  return parts.join(" ");
}

/* eslint-disable no-console */
// Use wrapper functions (not .bind) so test spies on console.warn/info/etc.
// are intercepted at call time rather than capturing the original reference.
const logWriters: Record<LogLevel, (message: string) => void> = {
  debug: (msg) => console.debug(msg),
  info: (msg) => console.info(msg),
  warn: (msg) => console.warn(msg),
  error: (msg) => console.error(msg),
};
/* eslint-enable no-console */

export function createLogger(module: string) {
  const minLevel = getLogLevel();

  function log(level: LogLevel, message: string, data?: Record<string, unknown>) {
    if (LEVEL_ORDER[level] < LEVEL_ORDER[minLevel]) return;

    const entry: LogEntry = {
      module,
      level,
      message,
      timestamp: new Date().toISOString(),
      data,
    };

    const formatted = formatEntry(entry);
    logWriters[level](formatted);
  }

  return {
    debug: (message: string, data?: Record<string, unknown>) => log("debug", message, data),
    info: (message: string, data?: Record<string, unknown>) => log("info", message, data),
    warn: (message: string, data?: Record<string, unknown>) => log("warn", message, data),
    error: (message: string, data?: Record<string, unknown>) => log("error", message, data),
  };
}

export const logger = createLogger("prophex");
