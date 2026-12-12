// 将 FastAPI OpenAPI 响应体 Schema 渲染为 TypeScript 响应契约模块。
// 与 `generate-contracts.mjs` 协同工作，避免前端 *-client.ts 手工抄写网关响应接口。

import { buildUnionLookup, resolveSchemaToTs } from "./openapi-request-contracts.mjs";

export const RESPONSE_SCHEMA_SPECS = [
  { schemaName: "PriceAlertResponse", exportName: "PriceAlertItem" },
  { schemaName: "ReportPlanOutcome", exportName: "ReportPlanOutcomeResponse" },
  { schemaName: "SignalEvent", exportName: "SignalEventResponse" },
  { schemaName: "PersonaViewPoint", exportName: "PersonaViewPointResponse" },
  { schemaName: "PersonaView", exportName: "PersonaViewResponse", optionalFields: ["cited_asset_ids"] },
  { schemaName: "ReportDigest", exportName: "ReportDigestSections" },
  { schemaName: "PriceLadderItem", exportName: "PriceLadderItemResponse" },
  { schemaName: "PositionResult", exportName: "ReportPositionResult" },
  { schemaName: "ReportBackgroundProvenance", exportName: "ReportBackgroundProvenance" },
  { schemaName: "ReportDegradation", exportName: "ReportDegradation" },
  {
    schemaName: "ReportRecognizedStructureEntry",
    exportName: "ReportRecognizedStructureEntry",
    optionalFields: ["bars_ago"],
  },
  { schemaName: "ReportUserDecision", exportName: "ReportUserDecisionResponse" },
];

const SCHEMA_EXPORT_BY_NAME = Object.fromEntries(
  RESPONSE_SCHEMA_SPECS.map((entry) => [entry.schemaName, entry.exportName]),
);

function isNullableSchema(schema) {
  return Array.isArray(schema?.anyOf) && schema.anyOf.some((branch) => branch?.type === "null");
}

export function renderResponseContractsModule(responseSchemas, unionSources) {
  const knownUnions = new Set(Object.keys(unionSources));
  const usedImports = new Set();
  const context = {
    knownUnions,
    usedImports,
    unionByValues: buildUnionLookup(unionSources),
    schemaExportByName: SCHEMA_EXPORT_BY_NAME,
  };

  const blocks = [];
  for (const spec of RESPONSE_SCHEMA_SPECS) {
    const schema = responseSchemas[spec.schemaName];
    if (!schema || typeof schema !== "object") {
      throw new Error(`Missing OpenAPI response schema: ${spec.schemaName}`);
    }
    const optionalOverrides = new Set(spec.optionalFields ?? []);
    const propLines = [];
    for (const [propName, propSchema] of Object.entries(schema.properties ?? {})) {
      const tsType = resolveSchemaToTs(propSchema, context);
      // 响应字段若在 Pydantic 中非可空（不含 null 分支）且非历史兼容可缺省字段，序列化时必定出现。
      const isOptional = isNullableSchema(propSchema) || optionalOverrides.has(propName);
      propLines.push(`  ${propName}${isOptional ? "?" : ""}: ${tsType};`);
    }
    blocks.push(`export interface ${spec.exportName} {\n${propLines.join("\n")}\n}`);
  }

  const lines = ["// 由 `pnpm run contracts:generate` 从 FastAPI OpenAPI 自动生成，请勿手改。", ""];
  if (usedImports.size > 0) {
    const sorted = [...usedImports].sort();
    lines.push(`import type { ${sorted.join(", ")} } from "./gateway-contracts";`);
    lines.push("");
  }
  lines.push(blocks.join("\n\n"));
  lines.push("");
  return lines.join("\n");
}
