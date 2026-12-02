/**
 * chat-client 的 SSE 解析与 CRUD。
 *
 * 解析器用 Response 流喂分片字节：钉跨分帧、`id:`=seq、空行分隔、keep-alive 忽略、
 * 最后见到的落库 seq 作为续传锚点。CRUD 用 mock 的 fetchGatewayJson 钉路径与解包。
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createChatSession, openChatMessageStream, openChatReplayStream } from "./chat-client";
import type { ChatSseLine } from "./chat-types";
import { GatewayRequestError } from "@/ui/lib/gateway-client";
import { readChatSseStream } from "./chat-sse-reader";

const fetchJsonMock = vi.hoisted(() => vi.fn());
vi.mock("@/ui/lib/gateway-client", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/ui/lib/gateway-client")>();
  return { ...original, fetchGatewayJson: fetchJsonMock };
});

function sseResponse(frames: string[]): Response {
  const encoder = new TextEncoder();
  const chunks = frames.map((frame) => encoder.encode(frame));
  return new Response(
    new ReadableStream<Uint8Array>({
      start(controller) {
        for (const chunk of chunks) {
          controller.enqueue(chunk);
        }
        controller.close();
      },
    }),
  );
}

describe("readChatSseStream", () => {
  it("parses id/data pairs and returns the last persisted seq", async () => {
    const response = sseResponse([
      'id: 3\ndata: {"type":"turn_start","turn_id":"t1","model":"m"}\n\n',
      'data: {"type":"text_delta","text":"你好"}\n\n',
      ": keep-alive\n\n",
      'id: 9\ndata: {"type":"turn_end","turn_id":"t1","status":"completed"}\n\n',
    ]);
    const seen: ChatSseLine[] = [];
    const lastSeq = await readChatSseStream<ChatSseLine>(response, (line) => seen.push(line));

    expect(seen.map((line) => line.event.type)).toEqual(["turn_start", "text_delta", "turn_end"]);
    expect(seen[0]?.seq).toBe(3);
    expect(seen[1]?.seq).toBeNull();
    expect(lastSeq).toBe(9);
  });

  it("reassembles events split across chunk boundaries", async () => {
    // 一条事件被从 JSON 中间劈开：`data: {"type":"text_` / `delta","text":"好"}\n\n`。
    const response = sseResponse(['data: {"type":"text_', 'delta","text":"好"}\n\n']);
    const seen: ChatSseLine[] = [];
    await readChatSseStream<ChatSseLine>(response, (line) => seen.push(line));
    expect(seen).toHaveLength(1);
    expect(seen[0]?.event).toEqual({ type: "text_delta", text: "好" });
  });

  it("drops a trailing partial event without a blank line", async () => {
    const response = sseResponse(['data: {"type":"text_delta","text":"完"}\n\n']);
    const seen: ChatSseLine[] = [];
    const lastSeq = await readChatSseStream<ChatSseLine>(response, (line) => seen.push(line));
    expect(seen).toHaveLength(1);
    expect(lastSeq).toBeNull();
  });
});

describe("openChatMessageStream", () => {
  const originalToken = import.meta.env.VITE_PROPHEX_LOCAL_TOKEN;
  const originalOrigin = import.meta.env.VITE_PROPHEX_GATEWAY_ORIGIN;

  beforeEach(() => {
    import.meta.env.VITE_PROPHEX_LOCAL_TOKEN = "test-token";
    import.meta.env.VITE_PROPHEX_GATEWAY_ORIGIN = "http://gateway.test";
  });

  afterEach(() => {
    import.meta.env.VITE_PROPHEX_LOCAL_TOKEN = originalToken;
    import.meta.env.VITE_PROPHEX_GATEWAY_ORIGIN = originalOrigin;
    vi.unstubAllGlobals();
  });

  it("POSTs to the messages endpoint with the local token and parses the stream", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(sseResponse(['id: 1\ndata: {"type":"turn_start","turn_id":"t","model":"m"}\n\n']));
    vi.stubGlobal("fetch", fetchMock);
    const seen: ChatSseLine[] = [];
    const lastSeq = await openChatMessageStream("chat_1", { content: "你好", referenced_report_ids: [] }, (line) =>
      seen.push(line),
    );
    expect(lastSeq).toBe(1);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("http://gateway.test/api/v1/chat/sessions/chat_1/messages");
    expect(String((init.headers as Record<string, string>)["X-Prophex-Token"])).toBe("test-token");
    expect(JSON.parse(String(init.body))).toEqual({ content: "你好", referenced_report_ids: [] });
    expect(seen[0]?.event.type).toBe("turn_start");
  });

  it("surfaces the gateway's own message on a non-OK response", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ error: "turn_active", message: "会话已有进行中的生成" }), {
          status: 409,
        }),
      ),
    );
    await expect(
      openChatMessageStream("chat_1", { content: "x", referenced_report_ids: [] }, () => undefined),
    ).rejects.toThrow("会话已有进行中的生成");
  });

  it("unpacks HTTP status and error message in openChatReplayStream as GatewayRequestError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            error: "chat_event_format_unsupported",
            message: "会话事件格式比当前网关更新，请升级网关后再续传。",
          }),
          { status: 409 },
        ),
      ),
    );
    await expect(openChatReplayStream("chat_1", 0, () => undefined)).rejects.toMatchObject({
      name: "GatewayRequestError",
      status: 409,
      message: "会话事件格式比当前网关更新，请升级网关后再续传。",
    });

    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 401 })));
    let caught: unknown = null;
    try {
      await openChatReplayStream("chat_1", 0, () => undefined);
    } catch (err) {
      caught = err;
    }
    expect(caught).toBeInstanceOf(GatewayRequestError);
    expect((caught as GatewayRequestError).status).toBe(401);
  });
});

describe("chat JSON endpoints", () => {
  it("createChatSession posts and unwraps the envelope", async () => {
    fetchJsonMock.mockResolvedValue({ data: { session_id: "chat_2", title: "新会话" } });
    const session = await createChatSession();
    expect(session.session_id).toBe("chat_2");
    expect(fetchJsonMock).toHaveBeenCalledWith("/api/v1/chat/sessions", expect.anything());
  });

  it("createChatSession sends the preallocated id and first-turn settings", async () => {
    fetchJsonMock.mockResolvedValue({
      data: { session_id: "chat_0123456789ab", title: "新会话", model: "deepseek-v4-pro", web_enabled: true },
    });
    await createChatSession({
      sessionId: "chat_0123456789ab",
      model: "deepseek-v4-pro",
      webEnabled: true,
    });

    expect(fetchJsonMock).toHaveBeenCalledWith("/api/v1/chat/sessions", {
      method: "POST",
      body: JSON.stringify({
        session_id: "chat_0123456789ab",
        model: "deepseek-v4-pro",
        web_enabled: true,
      }),
    });
  });

  it("omits an explicit null model so the server can fill the default", async () => {
    fetchJsonMock.mockResolvedValue({ data: { session_id: "chat_0123456789ab", title: "新会话" } });
    await createChatSession({ sessionId: "chat_0123456789ab", model: null });

    expect(fetchJsonMock).toHaveBeenCalledWith("/api/v1/chat/sessions", {
      method: "POST",
      body: JSON.stringify({ session_id: "chat_0123456789ab" }),
    });
  });
});
