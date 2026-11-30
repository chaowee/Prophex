import { describe, expect, it } from "vitest";

import { formatErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";

import { resolveWorkspaceNotice } from "./workspace-notice";

const REFRESH = "行情更新失败，显示上一份数据。";
const LAYERS = "上一个交易对还有 2 处改动没保存成功，切换后不再重试——那几处已经丢了。";

const key = (zh: string): ErrorFact => ({ kind: "key", zh });

function notice(over: Parameters<typeof resolveWorkspaceNotice>[0] = {}) {
  return resolveWorkspaceNotice({
    chartRefreshMessage: null,
    chartAssetNotice: null,
    ...over,
  });
}

function textOf(result: ReturnType<typeof resolveWorkspaceNotice>) {
  return result === null ? null : formatErrorFact(result.message);
}

describe("resolveWorkspaceNotice", () => {
  it("没有显式取数或图层通知时保持空白，不遮挡画布", () => {
    expect(notice()).toBeNull();
  });

  it("只有一件事时原样返回该句", () => {
    expect(textOf(notice({ chartRefreshMessage: key(REFRESH) }))).toBe(REFRESH);
    expect(textOf(notice({ chartAssetNotice: { message: key(LAYERS), tone: "error" } }))).toBe(LAYERS);
  });

  it("显式刷新失败与图层丢失告警同时成立时合并展示，不互相覆盖", () => {
    const text =
      textOf(
        notice({ chartRefreshMessage: key(REFRESH), chartAssetNotice: { message: key(LAYERS), tone: "error" } }),
      ) ?? "";
    expect(text).toContain(REFRESH);
    expect(text).toContain(LAYERS);
  });

  it("同一句话按内容去重，不重复播报", () => {
    expect(
      textOf(notice({ chartRefreshMessage: key(REFRESH), chartAssetNotice: { message: key(REFRESH), tone: "error" } })),
    ).toBe(REFRESH);
  });

  it("任一分项为失败时整条取 error 语气，纯提示保持 info", () => {
    expect(notice({ chartRefreshMessage: key(REFRESH) })?.tone).toBe("error");
    expect(notice({ chartAssetNotice: { message: key(LAYERS), tone: "error" } })?.tone).toBe("error");
    expect(
      notice({
        chartRefreshMessage: key(REFRESH),
        chartAssetNotice: { message: key("已移除图层，正在保存…"), tone: "info" },
      })?.tone,
    ).toBe("error");
    expect(notice({ chartAssetNotice: { message: key("已移除图层，正在保存…"), tone: "info" } })?.tone).toBe("info");
  });
});
