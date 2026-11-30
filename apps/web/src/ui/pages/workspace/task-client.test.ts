import { describe, expect, it, vi } from "vitest";

import type { CreateTaskPayload } from "@/generated/gateway-request-contracts";
import { createTask } from "./task-client";

// 回归：409（任务已存在）时服务端状态必须原样透传，
// completed/failed 不许被编造成 running。
const payload: CreateTaskPayload = {
  symbol: "BTCUSDT",
  output_language: "zh-CN",
  timeframe: "15m",
  reference_timeframes: ["1h"],
  objective_timeframe: "1h",
  workflow: { core_steps: ["technical_facts"] } as unknown as CreateTaskPayload["workflow"],
  reference_report_id: null,
  position_inputs: null,
};

function stubConflictStatus(status: string) {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: false,
      status: 409,
      statusText: "Conflict",
      json: async () => ({ detail: { task_id: "t-1", status } }),
    }),
  );
}

describe("createTask 409 recovery", () => {
  it("passes through a completed status instead of fabricating running", async () => {
    stubConflictStatus("completed");
    const result = await createTask(payload);
    expect(result.status).toBe("completed");
  });

  it("passes through failed status as-is", async () => {
    stubConflictStatus("failed");
    const result = await createTask(payload);
    expect(result.status).toBe("failed");
  });

  it("passes through queued status as-is", async () => {
    stubConflictStatus("queued");
    const result = await createTask(payload);
    expect(result.status).toBe("queued");
  });

  it("surfaces the error instead of inventing running for an unknown status", async () => {
    stubConflictStatus("frobninating");
    await expect(createTask(payload)).rejects.toThrow();
  });

  it("surfaces the error when a 409 carries no status at all", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 409,
        statusText: "Conflict",
        json: async () => ({ detail: { task_id: "t-1" } }),
      }),
    );
    await expect(createTask(payload)).rejects.toThrow();
  });
});
