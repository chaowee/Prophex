from __future__ import annotations

#: 官方下线但"仍可调用"的旧名：读到就按新名处理，免得旧设置里存着它而判成"不在清单中"。
DEEPSEEK_LEGACY_MODEL_ALIASES: dict[str, str] = {
    "deepseek-v4-flash": "deepseek-flash",
    "deepseek-v4-flash-vision-exp": "deepseek-flash",
}


def normalize_model_id(model: str | None) -> str:
    """把旧名映射到当前名；其余原样返回（是否在清单里由调用方判断）。"""
    candidate = (model or "").strip()
    return DEEPSEEK_LEGACY_MODEL_ALIASES.get(candidate, candidate)
