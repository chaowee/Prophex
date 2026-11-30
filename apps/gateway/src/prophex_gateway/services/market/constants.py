from __future__ import annotations

CACHE_TTL = 60
#: 后台快照刷新的节拍：`CACHE_TTL` 的一半。它同时是后台线的**判据**——快照旧过它就补一次
#: （`force=True`，因为常规路径会被 `_cache_expired` 的流短路挡住，见
#: `MarketService._snapshot_refresh_loop`）。代价是健康态每 30 秒一对上游调用。
SNAPSHOT_REFRESH_INTERVAL_SECONDS = CACHE_TTL / 2
CHART_POINT_LIMIT = 1000
CHART_CACHE_TTL_SECONDS = 30
SENTIMENT_CACHE_TTL_SECONDS = 60
SENTIMENT_MAX_CONCURRENCY = 4
# 记忆中的 readiness 快照最长可被复用多久。超过这个年龄就必须重新取证：
# 启动探针只跑一次，若无限期复用，一个启动时的 fail 会被当成当前状态发给前端。
READINESS_SNAPSHOT_TTL_SECONDS = 60

RUNNING_STATUS_TEXT = "running"
READY_STATUS_TEXT = "ready"
IDLE_STATUS_TEXT = "idle"
