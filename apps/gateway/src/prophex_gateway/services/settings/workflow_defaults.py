from __future__ import annotations

from prophex_gateway.models.settings import (
    DEFAULT_ANALYSIS_GLOBAL_TIMEOUT_SECONDS,
    DEFAULT_PROVIDER_REQUEST_TIMEOUT_SECONDS,
    DEFAULT_QUEUE_TIMEOUT_SECONDS,
    WorkflowDefaults,
)


def build_default_workflow_defaults() -> WorkflowDefaults:
    return WorkflowDefaults(
        provider_request_timeout_seconds=DEFAULT_PROVIDER_REQUEST_TIMEOUT_SECONDS,
        analysis_global_timeout_seconds=DEFAULT_ANALYSIS_GLOBAL_TIMEOUT_SECONDS,
        queue_timeout_seconds=DEFAULT_QUEUE_TIMEOUT_SECONDS,
    )
