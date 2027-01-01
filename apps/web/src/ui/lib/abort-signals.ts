export interface CombinedAbortSignal {
  signal: AbortSignal;
  cleanup: () => void;
}

export interface TimedAbortSignal {
  signal: AbortSignal;
  timedOut: () => boolean;
  cleanup: () => void;
}

export function isAbortLike(value: unknown): boolean {
  return typeof value === "object" && value !== null && (value as { name?: unknown }).name === "AbortError";
}

export function toAbortError(cause?: unknown): DOMException | Error {
  if (isAbortLike(cause)) {
    return cause as DOMException | Error;
  }
  return new DOMException("The operation was aborted.", "AbortError");
}

export function sleepWithSignal(ms: number, signal?: AbortSignal): Promise<void> {
  if (signal?.aborted) {
    return Promise.reject(toAbortError(signal.reason));
  }
  return new Promise<void>((resolve, reject) => {
    const onAbort = () => {
      clearTimeout(timer);
      reject(toAbortError(signal?.reason));
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

export function anySignal(signals: AbortSignal[]): CombinedAbortSignal {
  const controller = new AbortController();
  const handlers = new Map<AbortSignal, () => void>();
  const cleanup = () => {
    for (const [signal, handler] of handlers) {
      signal.removeEventListener("abort", handler);
    }
    handlers.clear();
  };
  const abortFrom = (signal: AbortSignal) => {
    controller.abort(signal.reason);
    cleanup();
  };

  for (const signal of signals) {
    if (signal.aborted) {
      abortFrom(signal);
      break;
    }
    const handler = () => abortFrom(signal);
    handlers.set(signal, handler);
    signal.addEventListener("abort", handler, { once: true });
  }
  return { signal: controller.signal, cleanup };
}

/** 将超时与可选外部取消信号合成为单一 `AbortSignal`，供 JSON 请求、SSE 握手与附件传输共用。 */
export function createTimedAbortSignal(timeoutMs: number, externalSignal?: AbortSignal): TimedAbortSignal {
  const timeoutController = new AbortController();
  let didTimeout = false;
  const timer = setTimeout(() => {
    didTimeout = true;
    timeoutController.abort();
  }, timeoutMs);
  const combined = externalSignal ? anySignal([externalSignal, timeoutController.signal]) : null;
  return {
    signal: combined?.signal ?? timeoutController.signal,
    timedOut: () => didTimeout,
    cleanup: () => {
      clearTimeout(timer);
      combined?.cleanup();
    },
  };
}
