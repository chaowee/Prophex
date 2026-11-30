"""章节标题的一致性：哪一份是活的，以及**正文里引到的章节名**是不是真发出去的那个标题。

标题表的 zh 那一份只有一个落点：`zh_role_contracts.py` 的 `ZH_SECTION_HEADINGS`，由
`templates.py` 末尾注入。标题本身此前**零断言**，所以漂移无声；而漂移的表现不是报错——
`services/technical/indicators.py` 的 RSI 极高/极低提醒写着"是否背离只看技术附录的
divergence_readings"，标题改了名而那句话没改，模型就被指向一个 prompt 里不存在的段落，
它不会报错，只会编。最后两条用例钉的就是这一对关系，以及"不许再有第二份 zh 标题表"。
"""

from __future__ import annotations

import re
from pathlib import Path

from prophex_gateway.services.prompt_builder import templates as _templates_pkg
from prophex_gateway.services.prompt_builder.sections import section_heading
from prophex_gateway.services.prompt_builder.templates import _SECTION_HEADINGS
from prophex_gateway.services.prompt_builder.zh_role_contracts import ZH_SECTION_HEADINGS

ZH_KEYS = set(ZH_SECTION_HEADINGS)
EN_KEYS = set(_SECTION_HEADINGS["en-US"])
# `services` 是命名空间包（没有 `__init__.py`，`__file__` 为 None），所以从有文件的那一层往上走。
# 正文（含注释）里引到章节名的地方都在这棵树里：标题与那些句子的关系由最后两条用例钉。
_SERVICES_ROOT = Path(_templates_pkg.__file__).parent.parent


def test_both_languages_offer_the_same_section_keys() -> None:
    """少一个键的表现是渲染时 `KeyError`——整份报告生成失败，而不是"那节没标题"。"""
    assert ZH_KEYS and EN_KEYS
    assert ZH_KEYS == EN_KEYS


def test_chinese_headings_come_from_the_injected_table() -> None:
    """`templates.py` 里那段 zh 字面量已被整块替换，这里钉住"活着的是哪一份"。"""
    assert _SECTION_HEADINGS["zh-CN"] is ZH_SECTION_HEADINGS


def test_every_heading_keeps_the_bare_marker_shape() -> None:
    for key, heading in ZH_SECTION_HEADINGS.items():
        assert re.fullmatch(r"=== [^=]+ ===", heading), f"{key} 的中文标题不再是 `=== … ===` 那一形"
    for key, heading in _SECTION_HEADINGS["en-US"].items():
        assert re.fullmatch(r"=== [^=]+ ===", heading), f"{key} 的英文标题不再是 `=== … ===` 那一形"


def test_prose_that_names_an_appendix_uses_the_rendered_title() -> None:
    """正文里写"只看技术附录的 …"那些句子，必须与真发出去的标题同字。

    判据不是"某个字符串等于某个字面量"（那只会两边一起改、永远绿），而是把**整棵 services 树**
    里出现的这类称呼收出来，逐个核对"当前是否真有一个标题含着它"：标题改名而句子没改，
    那句话就指向空处，这里红。
    """
    headings = [section_heading(key, "zh-CN") for key in sorted(ZH_KEYS)]
    named: set[str] = set()
    for path in _SERVICES_ROOT.rglob("*.py"):
        named.update(re.findall(r"(?:技术|情绪)(?:附录|补充)", path.read_text(encoding="utf-8")))

    assert named, "services 树里已不再出现任何附录称呼：这条断言失去对象，先确认句子被移去了哪"
    stray = sorted(name for name in named if not any(name in heading for heading in headings))
    assert not stray, (
        f"这些正文里的章节名不在当前任何标题里（模型会被指向一个不存在的段落）：{stray}"
    )


def test_chinese_headings_have_a_single_source() -> None:
    """`templates.py` 里不许再长出第二份 zh 标题表。

    两份的时刻是同一件事被写两遍，而只有注入的那一份会被读到：另一份改什么都不发生，
    编辑者却会以为自己在改行为——那正是 记下的漂移来源。
    """
    source = (_SERVICES_ROOT / "prompt_builder" / "templates.py").read_text(encoding="utf-8")

    assert "=== 交易风格约束 ===" not in source
    assert '_SECTION_HEADINGS["zh-CN"] = ZH_SECTION_HEADINGS' in source
