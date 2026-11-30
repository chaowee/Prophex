# Pure unit tests for workflow spec construction.
# These do not require the ``client`` fixture or live Binance API access.


from prophex_gateway.models.tasks import TaskCreateRequest, WorkflowConfig
from prophex_gateway.services.analysis.workflow_helpers import build_stage_specs


def test_reference_report_id_does_not_add_a_history_stage() -> None:
    request = TaskCreateRequest(
        symbol="BTCUSDT",
        workflow=WorkflowConfig(core_steps=["technical"]),
        reference_report_id="rpt_ignored",
    )
    stages = build_stage_specs(request, [("technical", "Technical", 1, False)])
    assert "history_reference" not in stages
