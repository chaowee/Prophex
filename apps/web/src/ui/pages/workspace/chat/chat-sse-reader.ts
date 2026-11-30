import { KeyedError } from "@/ui/lib/gateway-client";
import { getLocalToken } from "@/ui/lib/runtime-config";

export function sseHeaders(): HeadersInit {
  const headers: Record<string, string> = { Accept: "text/event-stream" };
  const token = getLocalToken();
  if (token) {
    headers["X-Prophex-Token"] = token;
  }
  return headers;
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
      const { done, value } = await reader.read();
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
