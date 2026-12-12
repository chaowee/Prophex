"""纯确定性研究事实、跨市场漏斗与持仓推演域包（无 LLM、零副作用）。"""

from prophex_gateway.services.research_facts.historical_analogs import scan_historical_analogs
from prophex_gateway.services.research_facts.market_breadth import MarketBreadthScanner
from prophex_gateway.services.research_facts.position_simulator import simulate_position_action
from prophex_gateway.services.research_facts.report_review import (
    aggregate_report_outcomes,
    build_report_to_now_diff,
)
from prophex_gateway.services.research_facts.research_facts_service import ResearchFactsService
from prophex_gateway.services.research_facts.session_flow import compute_session_flow
from prophex_gateway.services.research_facts.volume_profile import compute_volume_profile

__all__ = [
    "MarketBreadthScanner",
    "ResearchFactsService",
    "aggregate_report_outcomes",
    "build_report_to_now_diff",
    "compute_session_flow",
    "compute_volume_profile",
    "scan_historical_analogs",
    "simulate_position_action",
]
