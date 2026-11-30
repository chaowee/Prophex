interface BuildQueryOptions {
  limit?: number;
  offset?: number;
  symbol?: string;
  direction?: string;
}

export function buildQuery(options: BuildQueryOptions = {}) {
  const params = new URLSearchParams();
  if (typeof options.limit === "number") {
    params.set("limit", String(options.limit));
  }
  if (typeof options.offset === "number") {
    params.set("offset", String(options.offset));
  }
  if (options.symbol) {
    params.set("symbol", options.symbol);
  }
  if (options.direction) {
    params.set("direction", options.direction);
  }
  const query = params.toString();
  return query ? `?${query}` : "";
}
