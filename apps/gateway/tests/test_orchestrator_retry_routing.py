"""质量重试的缺陷路由（`orchestrator.helpers.route_defect_to_retry_persona`）。

这张路由表有一条**不可达**的路：Evaluator 报出来的缺陷一律带着
它看得见的那份成品的字段路径（`digest.…`），而路由只认角色名——`digest` 既不是可重试
角色也不是不可重试角色，它根本不是角色。于是"重试"对 LLM 报出来的缺陷永不发生，只有
编排层自己注入的缺陷能走到重试。下面的用例把两端都钉住：能路由的要路由，
不能路由的要**说清是哪一种不能**（"不可重试的角色"与"认不出的路径"是两件事）。
"""

from prophex_gateway.services.analysis.workflow_helpers import (
    DEFECT_SKIP_NON_RETRYABLE_PERSONA,
    DEFECT_SKIP_UNRECOGNIZED_LOCATION,
    route_defect_to_retry_persona,
)

#: 2026-10-09 BTCUSDT 那一跑真实的 Evaluator 缺陷串（`gateway.log` 与任务事件里逐字如此）。
OBSERVED_EVALUATOR_DEFECT = (
    "evidence_untraceable:digest.execution_and_risk[1] / position_result.account_capital、"
    "risk_per_trade、max_loss_amount、suggested_notional、suggested_size"
)


def test_no_defects_means_no_retry_and_no_reason() -> None:
    assert route_defect_to_retry_persona([]) == (None, None, None)


def test_role_qualified_locations_route_as_before() -> None:
    assert route_defect_to_retry_persona(
        ["unauthorized_reference:FinalReporter.analysis.direction"]
    ) == ("FinalReporter", "final_report", None)


def test_final_report_sections_route_to_the_persona_that_writes_them() -> None:
    """成品段上的缺陷归 FinalReporter —— 那是这一段唯一的写出者。"""
    for section in ("final_report", "summary", "digest", "structured_levels"):
        assert route_defect_to_retry_persona([f"evidence_untraceable:{section}.some_field"]) == (
            "FinalReporter",
            "final_report",
            None,
        ), section


def test_the_observed_evaluator_defect_routes_to_the_final_reporter() -> None:
    """回归：真实跑过的那条形状（两处位置用 ` / ` 与 `、` 串起来）。"""
    assert route_defect_to_retry_persona([OBSERVED_EVALUATOR_DEFECT]) == (
        "FinalReporter",
        "final_report",
        None,
    )


def test_a_section_root_without_a_dot_still_routes() -> None:
    assert route_defect_to_retry_persona(["evidence_untraceable:digest"]) == (
        "FinalReporter",
        "final_report",
        None,
    )


def test_a_non_retryable_persona_is_reported_as_such() -> None:
    for persona in ("Technical", "Sentiment", "Long", "Short", "Judge", "Evaluator"):
        assert route_defect_to_retry_persona([f"unauthorized_reference:{persona}.sections[1]"]) == (
            None,
            None,
            DEFECT_SKIP_NON_RETRYABLE_PERSONA,
        ), persona


def test_a_location_that_names_no_persona_is_not_called_a_persona() -> None:
    """`market_facts` 是输入层的名字，不是角色——说成"不可重试的角色"会让人去查一个不存在的角色。"""
    assert route_defect_to_retry_persona(["evidence_untraceable:market_facts.price_action"]) == (
        None,
        None,
        DEFECT_SKIP_UNRECOGNIZED_LOCATION,
    )
    assert route_defect_to_retry_persona(["nonsense_without_a_colon"]) == (
        None,
        None,
        DEFECT_SKIP_UNRECOGNIZED_LOCATION,
    )


def test_the_first_routable_defect_wins() -> None:
    """一条缺陷要重跑哪个角色由它指出的第一处可路由位置决定。"""
    assert route_defect_to_retry_persona(
        [
            "unauthorized_reference:Technical.analysis.direction",
            "unauthorized_reference:FinalReporter.report_digest.ic_verdict[0]",
        ]
    ) == ("FinalReporter", "final_report", None)
