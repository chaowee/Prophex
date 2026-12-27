// 将 FastAPI OpenAPI 请求体 Schema 渲染为 TypeScript 请求契约模块。
// 与 `generate-contracts.mjs` 协同工作，避免前端 *-client.ts 手工抄写写请求接口。

export const REQUEST_SCHEMA_SPECS = [
  { schemaName: "IndicatorSpec", exportName: "IndicatorSpecInput" },
  { schemaName: "PositionInputs", exportName: "PositionInputsPayload" },
  { schemaName: "WorkflowConfig", exportName: "WorkflowConfigPayload" },
  { schemaName: "TaskCreateRequest", exportName: "CreateTaskPayload" },
  { schemaName: "PriceAlertCreateRequest", exportName: "PriceAlertCreatePayload" },
];

const SCHEMA_EXPORT_BY_NAME = Object.fromEntries(
  REQUEST_SCHEMA_SPECS.map((entry) => [entry.schemaName, entry.exportName]),
);

export function buildUnionLookup(unionSources) {
  const lookup = new Map();
  for (const [typeName, values] of Object.entries(unionSources)) {
    const key = JSON.stringify(values);
    if (!lookup.has(key)) {
      lookup.set(key, typeName);
    }
  }
  return lookup;
}

export function resolveSchemaToTs(schema, context) {
  if (!schema || typeof schema !== "object") {
    throw new Error(`Unsupported empty OpenAPI schema fragment: ${JSON.stringify(schema)}`);
  }
  if (
    !["$ref", "allOf", "anyOf", "oneOf", "enum", "const", "type", "properties", "additionalProperties"].some(
      (key) => key in schema,
    )
  ) {
    return "unknown";
  }
  if (typeof schema.$ref === "string") {
    const refName = schema.$ref.replace(/^#\/components\/schemas\//, "");
    if (refName in context.schemaExportByName) {
      return context.schemaExportByName[refName];
    }
    if (context.knownUnions.has(refName)) {
      context.usedImports.add(refName);
      return refName;
    }
    throw new Error(`Unmapped OpenAPI schema $ref: ${schema.$ref}`);
  }
  if (Array.isArray(schema.allOf)) {
    const members = schema.allOf.map((branch) => resolveSchemaToTs(branch, context));
    if (members.length === 1) return members[0];
    return `(${members.join(" & ")})`;
  }
  if (Array.isArray(schema.anyOf) || Array.isArray(schema.oneOf)) {
    const branches = schema.anyOf ?? schema.oneOf;
    const members = [];
    for (const branch of branches) {
      const resolved = resolveSchemaToTs(branch, context);
      if (!members.includes(resolved)) members.push(resolved);
    }
    const ordered = [...members.filter((item) => item !== "null"), ...(members.includes("null") ? ["null"] : [])];
    const joined = ordered.join(" | ");
    return schema.nullable && !ordered.includes("null") ? `${joined} | null` : joined;
  }
  if (Array.isArray(schema.enum)) {
    const matched = context.unionByValues.get(JSON.stringify(schema.enum));
    if (matched) {
      context.usedImports.add(matched);
      return matched;
    }
    return schema.enum.map((value) => JSON.stringify(value)).join(" | ");
  }
  if ("const" in schema) {
    const matched = context.unionByValues.get(JSON.stringify([schema.const]));
    if (matched) {
      context.usedImports.add(matched);
      return matched;
    }
    return JSON.stringify(schema.const);
  }
  if (Array.isArray(schema.type)) {
    const members = schema.type.map((type) => resolveSchemaToTs({ ...schema, type }, context));
    return [...new Set(members)].join(" | ");
  }
  if (schema.type === "array") {
    if (!schema.items) {
      throw new Error(`OpenAPI array schema missing items: ${JSON.stringify(schema)}`);
    }
    const itemType = resolveSchemaToTs(schema.items, context);
    return itemType.includes(" | ") ? `(${itemType})[]` : `${itemType}[]`;
  }
  if (schema.type === "string") return "string";
  if (schema.type === "integer" || schema.type === "number") return "number";
  if (schema.type === "boolean") return "boolean";
  if (schema.type === "null") return "null";
  if (schema.type === "object" || schema.properties) {
    const required = new Set(Array.isArray(schema.required) ? schema.required : []);
    const properties = Object.entries(schema.properties ?? {});
    if (properties.length === 0) {
      const additional = schema.additionalProperties;
      if (additional && typeof additional === "object") {
        return `Record<string, ${resolveSchemaToTs(additional, context)}>`;
      }
      return "Record<string, unknown>";
    }
    const props = properties.map(
      ([key, value]) => `${JSON.stringify(key)}${required.has(key) ? "" : "?"}: ${resolveSchemaToTs(value, context)};`,
    );
    return `{ ${props.join(" ")} }`;
  }
  throw new Error(`Unsupported OpenAPI property schema: ${JSON.stringify(schema)}`);
}

export function renderRequestContractsModule(requestSchemas, unionSources) {
  const knownUnions = new Set(Object.keys(unionSources));
  const usedImports = new Set();
  const context = {
    knownUnions,
    usedImports,
    unionByValues: buildUnionLookup(unionSources),
    schemaExportByName: SCHEMA_EXPORT_BY_NAME,
  };

  const blocks = [];
  for (const { schemaName, exportName } of REQUEST_SCHEMA_SPECS) {
    const schema = requestSchemas[schemaName];
    if (!schema || typeof schema !== "object") {
      throw new Error(`Missing OpenAPI request schema: ${schemaName}`);
    }
    const required = new Set(Array.isArray(schema.required) ? schema.required : []);
    const propLines = [];
    for (const [propName, propSchema] of Object.entries(schema.properties ?? {})) {
      const tsType = resolveSchemaToTs(propSchema, context);
      const optionalMark = required.has(propName) ? "" : "?";
      propLines.push(`  ${propName}${optionalMark}: ${tsType};`);
    }
    blocks.push(`export interface ${exportName} {\n${propLines.join("\n")}\n}`);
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
