from __future__ import annotations

from decimal import Decimal

from _report_assembly_helpers import assemble_report

from prophex_gateway.services.report.report_number_audit import audit_report_numbers, numbers_in


def _payload(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "report_summary_thesis": "现价 100.00，目标 120.00。",
        "report_digest": {"market_structure": ["结构在 100.00 上方。"]},
    }
    base.update(overrides)
    return base


def test_numbers_are_found_next_to_chinese_text() -> None:
    assert [value for _, value in numbers_in("价格100.00，目标120.50")] == [
        Decimal("100.00"),
        Decimal("120.50"),
    ]


def test_a_price_without_a_source_is_a_warning() -> None:
    findings = audit_report_numbers(
        payload=_payload(),
        source_text="价格 100.00；目标 110.00；RSI 14。",
    )
    assert [(item.number, item.severity, item.location) for item in findings] == [
        ("120.00", "warning", "summary")
    ]


def test_rounding_from_a_more_precise_source_is_not_a_new_number() -> None:
    findings = audit_report_numbers(
        payload=_payload(
            report_summary_thesis="现价 97.12。",
            report_digest={},
        ),
        source_text="价格 97.1234；RSI 14。",
    )
    assert findings == []


def test_an_unsourced_ratio_is_only_info() -> None:
    findings = audit_report_numbers(
        payload=_payload(
            report_summary_thesis="风险回报比 2.5。",
            report_digest={},
        ),
        source_text="价格 100.00；RSI 14。",
    )
    assert len(findings) == 1
    assert findings[0].number == "2.5"
    assert findings[0].severity == "info"


def test_digest_chapter_prices_are_audited_too() -> None:
    findings = audit_report_numbers(
        payload=_payload(
            report_summary_thesis="现价 100.00。",
            report_digest={"execution_and_risk": ["回踩 130.00 入场。"]},
        ),
        source_text="价格 100.00；目标 110.00。",
    )
    assert [(item.number, item.location) for item in findings] == [("130.00", "digest")]


def test_system_anchored_levels_are_allowed_even_if_absent_from_the_prompt() -> None:
    findings = audit_report_numbers(
        payload=_payload(
            report_summary_thesis="失效位 95.00。",
            report_digest={},
        ),
        source_text="价格 100.00。",
        structured_levels={"invalidation_level": "95.00"},
    )
    assert findings == []


def test_emphasis_markers_and_sub_six_dollar_prices_are_audited_accurately() -> None:
    emphasized = audit_report_numbers(
        payload=_payload(
            report_summary_thesis="关键突破位 --97123.50-- 已站稳。",
            report_digest={},
        ),
        source_text="价格 97123.50；分析基于 4 个周期。",
    )
    assert emphasized == []

    sub_six = audit_report_numbers(
        payload=_payload(
            report_summary_thesis="现价 2.1000。",
            report_digest={"execution_and_risk": ["虚构目标 4.4900。"]},
        ),
        source_text="现价 2.1000；本次分析覆盖 4 个周期、3 根确认。",
    )
    assert [(item.number, item.severity, item.location) for item in sub_six] == [
        ("4.4900", "warning", "digest")
    ]


def test_coarse_source_never_endorses_fabricated_decimals_and_negative_emphasis_strips() -> None:
    hallucinated = audit_report_numbers(
        payload=_payload(
            report_summary_thesis="精确入场 87385.1489，参考收盘 87385.10，近期变化 ---2.5%--。",
            report_digest={},
        ),
        source_text="收盘 87385.1；变化 -2.5%。",
    )
    assert [(item.number, item.severity, item.location) for item in hallucinated] == [
        ("87385.1489", "warning", "summary")
    ]


def test_scientific_notation_and_unclosed_double_hyphen_prefix_are_parsed_cleanly() -> None:
    assert numbers_in("--64500 与 64000-65000 及 -64500") == [
        ("64500", Decimal("64500")),
        ("64000", Decimal("64000")),
        ("65000", Decimal("65000")),
        ("-64500", Decimal("-64500")),
    ]

    findings = audit_report_numbers(
        payload=_payload(
            report_summary_thesis="费率 0.0000123，观察 --64500，未授权计数 5。",
            report_digest={},
        ),
        source_text='{"funding_rate": 1.23e-05, "support": 64500}',
    )
    assert [(item.number, item.severity, item.location) for item in findings] == [
        ("5", "info", "summary")
    ]


def test_assembler_strips_bare_uuids_from_prose_without_corrupting_prices() -> None:
    report = assemble_report(
        {
            "report_summary_thesis": "价格在 65156.48 与手画水平线 9be47f5a-e9c9-48d2-a932-cf85e24e4269 同级互证。",
            "report_digest": {
                "market_structure": [
                    "手画趋势线 (9be47f5a-e9c9-48d2-a932-cf85e24e4269) 与 61074.86 重合。"
                ]
            },
        }
    )
    assert report.summary is not None
    assert "9be47f5a" not in report.summary.thesis
    assert "65156.48" in report.summary.thesis
    assert report.digest is not None
    assert report.digest.market_structure is not None
    assert "9be47f5a" not in report.digest.market_structure[0]
    assert "61074.86" in report.digest.market_structure[0]


def test_round_half_up_integer_rounding_and_stray_replacement_char_sanitization() -> None:
    # 59816.50 按标准四舍五入（ROUND_HALF_UP）取整为 59,817，不得被银行家舍入误报为新数字
    findings = audit_report_numbers(
        payload=_payload(
            report_summary_thesis="小时级筹码峰 59,817 构成现价摩擦。",
            report_digest={},
        ),
        source_text="poc_wall_price: 59816.50",
    )
    assert findings == []

    report = assemble_report(
        {
            "report_summary_thesis": "筹码峰 59,817\ufffd\ufffd压制现价。",
            "report_digest": {"market_structure": ["局部受阻\ufffd确认。"]},
        }
    )
    assert report.summary is not None
    assert "\ufffd" not in report.summary.thesis
    assert report.digest is not None and report.digest.market_structure is not None
    assert "\ufffd" not in report.digest.market_structure[0]


def test_english_sentence_final_prices_units_and_prose_dashes_are_audited_cleanly() -> None:
    extracted = numbers_in("Target is 999999. Secondary 120.00. Hold above 64,500.")
    assert [value for _, value in extracted] == [
        Decimal("999999"),
        Decimal("120.00"),
        Decimal("64500"),
    ]

    findings = audit_report_numbers(
        payload=_payload(
            report_summary_thesis=(
                "Price -- holding 64,500 -- eyes 999999. Pullback target 120.00. "
                "Moves 3 percent or 15 basis points remain noise."
            ),
            report_digest={},
        ),
        source_text="Price 64500.00; volatility 100.00.",
        language="en-US",
    )
    by_num = {item.number: item.severity for item in findings}
    assert by_num["999999"] == "warning"
    assert by_num["120.00"] == "warning"
    assert by_num["3"] == "info"
    assert by_num["15"] == "info"
    assert "64,500" not in by_num
    assert "64500" not in by_num
