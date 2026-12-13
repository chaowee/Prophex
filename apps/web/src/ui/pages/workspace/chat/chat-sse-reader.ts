import { KeyedError } from "@/ui/lib/gateway-client";
import { logger } from "@/ui/lib/logger";
import { getLocalToken } from "@/ui/lib/runtime-config";

export function sseHeaders(): HeadersInit {
  const headers: Record<string, string> = { Accept: "text/event-stream" };
  const token = getLocalToken();
  if (token) {
    headers["X-Prophex-Token"] = token;
  }
  return headers;
}

const SSE_IDLE_TIMEOUT_MS = 180_000;

function readChunkWithIdleTimeout(
  reader: ReadableStreamDefaultReader<Uint8Array>,
  idleTimeoutMs: number,
  signal?: AbortSignal,
): Promise<ReadableStreamReadResult<Uint8Array>> {
  return new Promise<ReadableStreamReadResult<Uint8Array>>((resolve, reject) => {
    let settled = false;
    const timer = window.setTimeout(() => {
      if (settled) return;
      settled = true;
      void reader.cancel("sse_idle_timeout").catch((err: unknown) => {
        logger.debug("SSE reader cancel failed", { error: String(err) });
      });
      reject(new KeyedError("会话连接长时间无响应"));
    }, idleTimeoutMs);
    const onAbort = () => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      reject(new DOMException("SSE read aborted", "AbortError"));
    };
    if (signal) {
      if (signal.aborted) {
        onAbort();
        return;
      }
      signal.addEventListener("abort", onAbort, { once: true });
    }
    reader.read().then(
      (result) => {
        if (settled) return;
        settled = true;
        window.clearTimeout(timer);
        signal?.removeEventListener("abort", onAbort);
        resolve(result);
      },
      (error: unknown) => {
        if (settled) return;
        settled = true;
        window.clearTimeout(timer);
        signal?.removeEventListener("abort", onAbort);
        reject(error);
      },
    );
  });
}

/**
 * 读一条 SSE 流直到服务器结束或 `signal` 中止。
 *
 * 解析规则与网关一致：`id:` 行是最后一条 data 的落库 seq；空行是事件分隔符；
 * `: keep-alive` 注释行忽略。返回值是最后见到的 seq（重连时的 `after_seq`）。
 */
export async function readChatSseStream<
  TLine extends { seq: number | null; event: unknown } = { seq: number | null; event: unknown },
>(response: Response, onEvent: (line: TLine) => void, signal?: AbortSignal): Promise<number | null> {
  if (!response.body) {
    throw new KeyedError("SSE 响应没有正文");
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffered = "";
  let lastSeq: number | null = null;
  let currentSeq: number | null = null;
  let dataBuffer = "";
  const finishLine = () => {
    if (dataBuffer.length > 0) {
      const event: unknown = JSON.parse(dataBuffer);
      onEvent({ seq: currentSeq, event } as TLine);
      if (currentSeq !== null) {
        lastSeq = currentSeq;
      }
    }
    dataBuffer = "";
    currentSeq = null;
  };
  try {
    for (;;) {
      if (signal?.aborted) {
        throw new DOMException("SSE read aborted", "AbortError");
      }
      const { done, value } = await readChunkWithIdleTimeout(reader, SSE_IDLE_TIMEOUT_MS, signal);
      if (done) {
        finishLine();
        return lastSeq;
      }
      buffered += decoder.decode(value, { stream: true });
      let newlineIndex = buffered.indexOf("\n");
      while (newlineIndex !== -1) {
        const line = buffered.slice(0, newlineIndex).replace(/\r$/, "");
        buffered = buffered.slice(newlineIndex + 1);
        if (line.startsWith("id:")) {
          const parsed = Number.parseInt(line.slice(3).trim(), 10);
          currentSeq = Number.isFinite(parsed) ? parsed : null;
        } else if (line.startsWith("data:")) {
          dataBuffer += line.slice(5).trim();
        } else if (line.trim().length === 0) {
          finishLine();
        }
        newlineIndex = buffered.indexOf("\n");
      }
    }
  } finally {
    reader.releaseLock();
  }
}
