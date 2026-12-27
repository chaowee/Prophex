"""Reusable Pydantic v2 field validators shared across model definitions.

Pydantic v2 validators must be attached to the model class itself, so a plain
shared function cannot replace the ``@field_validator`` boilerplate. Instead we
expose factory functions that return a fully-decorated classmethod, which can be
assigned as a class-level attribute. ``ModelMetaclass`` collects validators by
inspecting the class namespace for the ``__pydantic_field_validator__`` marker,
so the assigned attribute name is irrelevant to Pydantic — only the field name
passed to the factory matters.
"""

from __future__ import annotations

from typing import Any

from pydantic import field_validator

from prophex_gateway.contracts.generated import (
    OutputLanguage,
)
from prophex_gateway.localization import normalize_output_language


def output_language_validator(field_name: str = "output_language") -> Any:
    """Build a ``before`` field validator that normalizes an output-language field.

    Usage::

        _normalize_output_language = output_language_validator

    For fields named differently (e.g. ``language``)::

        _normalize_language = output_language_validator("language")
    """

    @field_validator(field_name, mode="before")
    def _validator(cls: Any, value: str | None) -> OutputLanguage:
        return normalize_output_language(value)

    return _validator
