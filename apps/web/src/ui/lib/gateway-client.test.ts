import { afterEach, describe, expect, it, vi } from "vitest";

import { describeGatewayError, fetchGatewayJson, GatewayRequestError } from "./gateway-client";

describe("describeGatewayError", () => {
  it("repeats what the gateway said instead of translating every 404 into 'endpoint missing'", async () => {
    // 实机踩过：新增自选时输入 doge（而非 DOGEUSDT），网关如实回了「未找到交易对 DOGE」，
    // 但前端按状态码把它翻成"接口不存在，可能是 Gateway 地址错误或前后端版本不一致"，
    // 把人引去排查网关。服务端给了可显示的消息时就照说。
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 404,
        statusText: "Not Found",
        json: async () => ({ detail: { error: "symbol_not_found", message: "未找到交易对 DOGE" } }),
      }),
    );

    const error = await fetchGatewayJson("/api/v1/watchlist", { method: "POST" }).catch((cause: unknown) => cause);

    expect(describeGatewayError(error, "自选列表")).toBe("未找到交易对 DOGE");
  });

  it("falls back to the endpoint copy when the gateway gives no readable message", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 404,
        statusText: "Not Found",
        json: async () => ({ detail: "Not Found" }),
      }),
    );

    const error = await fetchGatewayJson("/api/v1/watchlist").catch((cause: unknown) => cause);

    expect(describeGatewayError(error, "自选列表")).toBe(
      "自选列表接口不存在，可能是 Gateway 地址错误或前后端版本不一致。",
    );
  });

  it("calls a malformed 200 what it is, instead of saying the gateway is unavailable", async () => {
    // 网关活着、也回了 200——坏的是那一包内容。让它塌进「当前不可用」，
    // 会把人推去重启一个没坏的进程。它也不该被当成网络故障重试。
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      statusText: "OK",
      json: async () => {
        throw new SyntaxError('Unexpected token "<", "<html>" is not valid JSON');
      },
    });
    vi.stubGlobal("fetch", fetchMock);

    const error = await fetchGatewayJson("/api/v1/watchlist").catch((cause: unknown) => cause);

    expect(error).toBeInstanceOf(GatewayRequestError);
    expect((error as GatewayRequestError).kind).toBe("parse");
    expect(describeGatewayError(error, "自选列表")).toBe("自选列表回包读不出（响应不是合法 JSON）。");
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("keeps the actionable local-token hint for auth failures", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 401,
        statusText: "Unauthorized",
        json: async () => ({ detail: { error: "invalid_local_token", message: "本地 token 不匹配。" } }),
      }),
    );

    const error = await fetchGatewayJson("/api/v1/watchlist").catch((cause: unknown) => cause);

    expect(describeGatewayError(error, "自选列表")).toContain("重新启动 Prophex");
  });
});

describe("fetchGatewayJson", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("does not silently retry a non-idempotent write", async () => {
    const fetchMock = vi.fn().mockRejectedValue(new TypeError("network"));
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      fetchGatewayJson("/api/v1/tasks", {
        method: "POST",
        body: JSON.stringify({ symbol: "BTCUSDT" }),
      }),
    ).rejects.toThrow("Gateway request failed.");

    expect(fetchMock).toHaveBeenCalledTimes(1);
    vi.unstubAllGlobals();
  });

  it("unwraps the standard FastAPI error envelope without losing business detail", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 409,
        statusText: "Conflict",
        json: async () => ({
          detail: {
            error: "task_already_active",
            message: "该交易对已有进行中的分析任务。",
            detail: { task_id: "task_existing", status: "running" },
          },
        }),
      }),
    );

    await expect(fetchGatewayJson("/api/v1/tasks", { method: "POST" })).rejects.toMatchObject({
      message: "该交易对已有进行中的分析任务。",
      detail: { task_id: "task_existing", status: "running" },
    });

    vi.unstubAllGlobals();
  });

  it("keeps a successful GET response readable when an external signal is present", async () => {
    const externalController = new AbortController();
    const fetchMock = vi.fn().mockImplementation((_input: RequestInfo | URL, init?: RequestInit) => {
      const requestSignal = init?.signal;
      return Promise.resolve({
        ok: true,
        json: async () => {
          expect(requestSignal?.aborted).toBe(false);
          return { items: [{ symbol: "BTCUSDT" }] };
        },
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      fetchGatewayJson<{ items: Array<{ symbol: string }> }>("/api/v1/watchlist", {
        signal: externalController.signal,
      }),
    ).resolves.toEqual({ items: [{ symbol: "BTCUSDT" }] });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("rethrows AbortError without retrying when the external signal aborts a GET", async () => {
    const externalController = new AbortController();
    const fetchMock = vi.fn().mockImplementation((_input: RequestInfo | URL, init?: RequestInit) => {
      return new Promise<never>((_resolve, reject) => {
        init?.signal?.addEventListener(
          "abort",
          () => reject(new DOMException("The operation was aborted.", "AbortError")),
          { once: true },
        );
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    const request = fetchGatewayJson("/api/v1/watchlist", {
      signal: externalController.signal,
    });
    externalController.abort();

    const caught = await request.catch((cause: unknown) => cause);
    expect(caught).toMatchObject({ name: "AbortError" });
    expect(caught).not.toBeInstanceOf(GatewayRequestError);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("aborts response body parsing and retry backoff immediately when external signal aborts", async () => {
    const bodyController = new AbortController();
    const bodyFetch = vi.fn().mockImplementation((_input: RequestInfo | URL, init?: RequestInit) =>
      Promise.resolve({
        ok: true,
        status: 200,
        json: () =>
          new Promise<never>((_resolve, reject) => {
            init?.signal?.addEventListener(
              "abort",
              () => reject(new DOMException("The operation was aborted.", "AbortError")),
              { once: true },
            );
          }),
      }),
    );
    vi.stubGlobal("fetch", bodyFetch);

    const bodyRequest = fetchGatewayJson("/api/v1/watchlist", { signal: bodyController.signal });
    await Promise.resolve();
    bodyController.abort();
    await expect(bodyRequest).rejects.toMatchObject({ name: "AbortError" });

    const backoffController = new AbortController();
    const backoffFetch = vi.fn().mockRejectedValue(new TypeError("transient network error"));
    vi.stubGlobal("fetch", backoffFetch);

    const backoffRequest = fetchGatewayJson("/api/v1/watchlist", { signal: backoffController.signal });
    await Promise.resolve();
    backoffController.abort();
    await expect(backoffRequest).rejects.toMatchObject({ name: "AbortError" });
    expect(backoffFetch).toHaveBeenCalledTimes(1);
  });

  it("preserves timeout errors without retrying", async () => {
    const fetchMock = vi.fn().mockImplementation((_input: RequestInfo | URL, init?: RequestInit) => {
      return new Promise<never>((_resolve, reject) => {
        init?.signal?.addEventListener(
          "abort",
          () => reject(new DOMException("The operation was aborted.", "AbortError")),
          { once: true },
        );
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    // 超时错误的类型经它的公开 `name` 断言（类本身不再从导出面伸出）。
    await expect(fetchGatewayJson("/api/v1/watchlist", { timeoutMs: 1 })).rejects.toMatchObject({
      name: "GatewayTimeoutError",
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("keeps localized business messages but never renders an English internal error", () => {
    expect(describeGatewayError(new GatewayRequestError("图层所属分组已锁定", { kind: "unknown" }), "图层")).toBe(
      "图层所属分组已锁定",
    );
    expect(
      describeGatewayError(new GatewayRequestError("Gateway origin is not configured.", { kind: "unknown" }), "工作台"),
    ).toBe("工作台当前不可用。");
  });

  it("surfaces the gateway's own refusal verbatim instead of the fallback", async () => {
    // 后端的明确拒绝（422）带着它自己那句能读懂的话。那句话必须**原话**到用户眼前：
    // 兜底文案（"分析任务当前不可用"）会把一次明确的拒绝说成一次故障，用户就不知道该改哪里。
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 422,
        statusText: "Unprocessable Entity",
        json: async () => ({
          detail: {
            error: "invalid_workflow",
            message: "裁判步骤依赖多空辩论，不能单独启用",
          },
        }),
      }),
    );

    const error = await fetchGatewayJson("/api/v1/tasks", { method: "POST" }).catch((cause: unknown) => cause);

    expect(describeGatewayError(error, "分析任务")).toContain("裁判步骤依赖多空辩论，不能单独启用");
  });

  it("retries an idempotent GET on a transient network error and succeeds", async () => {
    // 正路径：HTTP GET 遇瞬时网络失败应重试并最终成功——只钉"不重试"的负路径测试不住全部。
    const fetchMock = vi
      .fn()
      .mockRejectedValueOnce(new TypeError("fetch failed"))
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ items: [{ symbol: "BTCUSDT" }] }),
      });
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchGatewayJson<{ items: Array<{ symbol: string }> }>("/api/v1/watchlist")).resolves.toEqual({
      items: [{ symbol: "BTCUSDT" }],
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
