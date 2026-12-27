"""「哪个角色收到哪些层」与「这些层里哪些名字可以被引用」的**唯一来源**。

这个事实很容易散成**三**处互不知道的声明：渲染层的内联判断
（`prompt_builder_service` 里那些 `result.persona in {...}`）、角色契约的手抄清单
（`output_contract.default_data_sources_for_persona`）、以及校验器的白名单
（`pop_normalizer._VALID_DATA_SOURCES`）。三处漂移的表现是**模型说了真话却被判降级**：
实测出现过 `market_regime`（发给全部八个角色，白名单里没有它）与
`technical_reference_timeframes`（发给三个角色，白名单里是另一个名字）。

所以三处都从这张表派生：渲染按 `receives` 决定收不收、契约按 `citable_sources`
生成默认清单、校验器按 `all_citable_sources` 决定接受什么。

**判据只有一条**：一个角色收到的每一个层都**可以**被它引用。这条规则不可能惩罚真话——
模型引用自己真读到的东西，不该被判无效。校验器因此是"能力白名单"而不是"纪律白名单"；
角色纪律（谁能下什么结论）住在角色指令与 `ZH_ROLE_BOUNDARIES` 里，不在这里。

**子块名**（`citable`）存在的理由：有些层的名字与它内部子块的名字不是同一个
（`canvas_context` 里装的是 `chart_content` / `fibonacci_readouts` / …；
`final_report` 里装的是 `final_report_digest` / `final_position_result` / …）。
模型引用的是子块，所以两个名字都要认。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Mapping, cast, get_args

from prophex_gateway.contracts.generated import TECHNICAL_INPUT_AUDIENCE
from prophex_gateway.models.prompting import (
    _VISIBLE_PRIOR_PERSONAS,
    FINAL_REPORT_PERSONAS,
    PersonaType,
)

ALL_PERSONAS: Final[frozenset[PersonaType]] = frozenset(
    cast(tuple[PersonaType, ...], get_args(PersonaType))
)

_PRIOR_SUMMARY_AUDIENCE: Final[frozenset[str]] = frozenset({"Evaluator"}) | frozenset(
    # **从可见性那张表派生**：`models.prompting._VISIBLE_PRIOR_PERSONAS` 是"谁能看到谁的摘要"
    # 的唯一来源（`workflow_stages.filter_prior_summaries` 按它过滤），而 Evaluator
    # 在那里是特例（看全部）。空集（Sentiment / Technical）意味着那一层根本不会出现——
    # 在这里再抄一遍就会多出一份"谁看得见摘要"的声明。
    persona
    for persona, visible in _VISIBLE_PRIOR_PERSONAS.items()
    if visible
)


@dataclass(frozen=True)
class PromptLayer:
    """一个提示词层。

    `key` 既是渲染时的标题键（`section_heading` 查它），也是模型在正文里看到的名字——
    两者同一个字符串是刻意的：正文里显示 `=== 市场环境速览 ===`、而契约里叫它
    `market_regime_summary` 的那种错位，正是"引用得到不认"的根源。
    """

    key: str
    audience: frozenset[str]
    #: 层内部子块的名字（层名本身恒可引用，不必列在这里）。
    citable: tuple[str, ...] = ()


def _everyone() -> frozenset[str]:
    return ALL_PERSONAS


def _technical_section_audience(section: str) -> frozenset[str]:
    if TECHNICAL_INPUT_AUDIENCE[section] == "technical":
        return frozenset({"Technical"})
    return _everyone()


_NON_SENTIMENT: Final[frozenset[str]] = ALL_PERSONAS - frozenset({"Sentiment"})
_PLAN_AUDIENCE: Final[frozenset[str]] = ALL_PERSONAS - frozenset({"Sentiment", "Technical"})


_LAYERS: Final[tuple[PromptLayer, ...]] = (
    # —— 指令层：说的是"怎么干"，不是"读到了什么"。模型引用自己的指令是怪事但无害，
    # 所以它们同样可引用：判据是"收到的都能引用"，不为指令开一个例外。
    PromptLayer("market_regime", _everyone()),
    PromptLayer("trading_style", _everyone()),
    PromptLayer(
        "decision_discipline",
        _everyone(),
        # `cross_persona_alerts` 会以自己的一段标题追加进这一层（`_populate_data_layers`），
        # 所以它也是"模型看得见的输入"。不登记为子块名的话，模型引用自己刚读到的
        # 那段警告会被判 `invalid_data_source`——双向断言对它就是盲的（它不是一个"层"，
        # 断言只比层名）。
        ("cross_persona_alerts",),
    ),
    PromptLayer("output_format", _everyone()),
    # —— 数据层
    PromptLayer(
        "market_facts",
        _technical_section_audience("market_facts"),
        ("backgrounds", "recognized_structures", "forming_bar_context", "intrabar_regime_shock"),
    ),
    PromptLayer(
        "canvas_context",
        _NON_SENTIMENT,
        # 这一层的三个子块：图上资产、斐波那契比例读数、手画资产几何读数。
        # 位族与九条信号不在这里——它们按周期住 `market_facts.backgrounds`。
        (
            "chart_content",
            "fibonacci_readouts",
            "geometry_readouts",
        ),
    ),
    PromptLayer("derivatives_context", _everyone()),
    PromptLayer("deterministic_technical_assessment", _NON_SENTIMENT),
    PromptLayer(
        "deterministic_sentiment_assessment",
        _everyone(),
        # 四状态判据（`market_sentiment.SENTIMENT_STATES_RUBRIC_*`）逐字教模型"在 key_points 里
        # 引用证据键"，指的是这一层 `sentiment_context` 里的读数键，所以全部登记：
        # 照契约引用 `taker_buy_sell_ratio_1h` 而没登记的话会被判 `invalid_key_point_evidence`
        # → 阶段降级——"说了真话却被判降级"；而裸子串匹配又让 `along the way` 这类
        # 垃圾引用照过（同一处匹配口径的两个方向都错，见 `evidence_references_known_source`）。
        (
            "sentiment_context",
            "funding_rate",
            "global_long_short_ratio",
            "top_trader_position_ratio",
            "taker_buy_sell_ratio",
            "taker_buy_sell_ratio_1h",
            "open_interest",
            "price_oi_interaction",
            "spot_perp_flow",
        ),
    ),
    PromptLayer("structured_levels", _NON_SENTIMENT),
    PromptLayer("execution_plans", _PLAN_AUDIENCE),
    PromptLayer("segment_context", _NON_SENTIMENT),
    PromptLayer(
        "prior_summaries",
        _PRIOR_SUMMARY_AUDIENCE,
        # 正文的标题是"上游分析摘要"，契约里那个名字是 `prior_persona_summaries`。
        ("prior_persona_summaries",),
    ),
    PromptLayer(
        "reference_context",
        _everyone(),
        # 契约里叫 `history_reference`。
        ("history_reference",),
    ),
    PromptLayer(
        "final_report",
        FINAL_REPORT_PERSONAS,
        (
            "final_report_summary",
            "final_report_digest",
            "final_report_structured_levels",
            "final_position_result",
        ),
    ),
    PromptLayer(
        "post_judge_ruling",
        FINAL_REPORT_PERSONAS,
        ("final_structured_levels", "ruling_contradictions"),
    ),
    PromptLayer("strategic_boundaries", frozenset({"Long", "Short"})),
    PromptLayer("strategic_anchor", frozenset({"Judge", "FinalReporter", "Evaluator"})),
    PromptLayer("position_parameters", frozenset({"FinalReporter"})),
    PromptLayer(
        "technical_reference_timeframes",
        frozenset({"Technical", "FinalReporter", "Evaluator"}),
    ),
    PromptLayer(
        "technical_appendix",
        _technical_section_audience("technical_appendix"),
        (
            "price_structure",
            "multi_window_structure",
            "indicator_readings",
            "divergence_readings",
        ),
    ),
    PromptLayer(
        "sentiment_appendix",
        frozenset({"Sentiment", "FinalReporter", "Evaluator"}),
        # 拥挤组那五格住在情绪附录，而不是 derivatives_context 的整份 dump 里：
        # 模型要能按名字把它们写进 evidence / data_sources_used。
        (
            "realized_vol_percentile",
            "crowding_volatility_regime",
            "crowding_high_pct",
            "crowding_low_pct",
            "crowding_state",
        ),
    ),
)

BY_KEY: Final[Mapping[str, PromptLayer]] = {layer.key: layer for layer in _LAYERS}


def receives(persona: PersonaType | str, key: str) -> bool:
    """这个角色收得到这一层吗。渲染层的**唯一**判据。"""
    layer = BY_KEY.get(key)
    return layer is not None and persona in layer.audience


def citable_sources(persona: PersonaType | str) -> tuple[str, ...]:
    """这个角色**可以声明**的来源名：它收到的每个层名 + 那些层的子块名。

    顺序稳定（按层在表里的次序），因为契约把它渲染进 JSON 模式，而"同一输入两次分析
    给出两种顺序"是没必要的抖动。
    """
    names: list[str] = []
    for layer in _LAYERS:
        if persona not in layer.audience:
            continue
        for name in (layer.key, *layer.citable):
            if name not in names:
                names.append(name)
    return tuple(names)


def all_citable_sources() -> frozenset[str]:
    """校验器的接受集合：任一角色能引用的名字都在里面。

    **不是按角色分的**：`data_sources_used` 的校验只问"这个名字是不是本系统的东西"，
    不替模型回忆"你这个角色收没收到它"。按角色分会让一条越权引用变成一次静默降级，
    而越权本身该由角色指令说，不该由校验器默默扣分。
    """
    names: set[str] = set()
    for layer in _LAYERS:
        names.add(layer.key)
        names.update(layer.citable)
    return frozenset(names)


_OWNER: Final[Mapping[str, str]] = {
    name: layer.key for layer in _LAYERS for name in (layer.key, *layer.citable)
}


def owning_layer(name: str) -> str | None:
    """这个名字住在哪一层。用来判断"它这次到底在不在这份提示词里"。"""
    return _OWNER.get(name)


def citable_sources_in(
    persona: PersonaType | str, present: frozenset[str] | set[str]
) -> tuple[str, ...]:
    """这个角色在这次渲染里**真正读得到**的来源名：层存在，名字才在。

    与 `citable_sources` 的区别是"这一次"。契约里把整份清单摆给模型是在邀请它引用
    并不存在的东西（画布那一层没有人工图层时整层消失），所以默认清单按 `present` 过滤：
    名单说的必须是这份提示词里真有的块。
    """
    return tuple(name for name in citable_sources(persona) if owning_layer(name) in present)


def evidence_tokens() -> frozenset[str]:
    """`evidence` 侧认得出的 token：来源名 + 角色名。

    evidence 用的是**子串包含**（`pop_normalizer.evidence_references_known_source`），
    所以不带尾点也能认出子路径引用（`market_facts.` 与 `market_facts` 等价）。
    这里刻意用同一个集合：两条通道认同一批名字，就没有"data_sources_used 认、evidence 不认"
    这种半边漂移。
    """
    return all_citable_sources() | ALL_PERSONAS
