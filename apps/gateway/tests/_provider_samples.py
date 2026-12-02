"""重放样本的装载（`samples/README.md` 是格式与录制方式的说明）。

样本是**数据**，不是用例：这份模块只负责把 `samples/*.json` 读成有类型的记录，并把
"这一条期望什么"原样交出去。判定本身在 `test_provider_replay.py` 里，用的是真校验器。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from prophex_gateway.models.prompting import DeterministicAnalysisBundle, PersonaType
from prophex_gateway.models.reports import StructuredLevels

SAMPLES_DIR = Path(__file__).resolve().parent / "samples"


def deterministic_bundle() -> DeterministicAnalysisBundle:
    """重放用的确定性包——**与生产同形**：带着结构化价位。

    生产路径上 `structured_levels` 总会给出价位，而 `PopValidatorService.validate` 第一步就是
    "把 POP 里的四个价位**锚定**到系统价位"（覆盖模型写的值）。夹具里少了这一块，每一个
    Technical 样本都会被判 `missing_structured_levels`——那是夹具的毛病，不是模型输出的毛病。
    """
    from _canvas_prompt_sample import _deterministic

    return _deterministic().model_copy(
        update={
            "structured_levels": StructuredLevels(
                observation_zone="97.00 - 100.00",
                invalidation_level="95.00",
                target_level="110.00",
                entry_hint="99.00",
            )
        }
    )


@dataclass(frozen=True)
class ProviderSample:
    path: Path
    persona: PersonaType
    source: str
    model: str | None
    finish_reason: str | None
    prompt_chars: int | None
    raw_output: str
    outcome: str
    degraded_reason_contains: tuple[str, ...]

    @property
    def is_live(self) -> bool:
        return self.source == "live"


def _require(payload: dict[str, Any], key: str, path: Path) -> Any:
    if key not in payload:
        raise AssertionError(f"样本 {path.name} 缺 {key!r}——格式见 samples/README.md")
    return payload[key]


def load_samples() -> list[ProviderSample]:
    """按文件名排序读全部样本。**格式错了就抛**，不静默跳过（跳过会让这条账悄悄失效）。"""
    samples: list[ProviderSample] = []
    persona_adapter: TypeAdapter[PersonaType] = TypeAdapter(PersonaType)
    for path in sorted(SAMPLES_DIR.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        expect = _require(payload, "expect", path)
        samples.append(
            ProviderSample(
                path=path,
                persona=persona_adapter.validate_python(_require(payload, "persona", path)),
                source=str(payload.get("source", "unknown")),
                model=payload.get("model"),
                finish_reason=payload.get("finish_reason"),
                prompt_chars=payload.get("prompt_chars"),
                raw_output=str(_require(payload, "raw_output", path)),
                outcome=str(_require(expect, "outcome", path)),
                degraded_reason_contains=tuple(expect.get("degraded_reason_contains", [])),
            )
        )
    return samples
