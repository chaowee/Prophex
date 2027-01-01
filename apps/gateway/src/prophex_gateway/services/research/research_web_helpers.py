"""战略研究联网结果清洗、去重与证据卡片装配辅助函数。"""

from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urlparse

from prophex_gateway.localization import localize
from prophex_gateway.models.research import (
    ResearchEvidenceCard,
    ResearchProvenanceEntry,
)

_FOREIGN_NOISE_SCRIPT_RE = re.compile(
    r"[\u0400-\u04ff\u0590-\u06ff\u0e00-\u0e7f\u1ea0-\u1ef9\u0102\u0103\u0110\u0111\u01a0\u01a1\u01af\u01b0\u3040-\u30ff\uac00-\ud7af]"
)
_FOREIGN_LOCALE_SEGMENT_RE = re.compile(
    r"/(?:uk|ru|vi|vietnamese|es|pt|tr|ar|id|ko|ja|fr|de|pl|th|it|nl)/",
    re.IGNORECASE,
)
_LATEX_NOISE_RE = re.compile(
    r"\\+[a-zA-Z]+(?:\{[^{}]*\})*|\\+[()$[\]]|\*{2,}|_{2,}|`+|\s*#{1,6}\s+"
)


def is_noisy_foreign_web_item(title: str, snippet: str, url: str) -> bool:
    if _FOREIGN_NOISE_SCRIPT_RE.search(title) or _FOREIGN_NOISE_SCRIPT_RE.search(snippet):
        return True
    return bool(_FOREIGN_LOCALE_SEGMENT_RE.search(url))


def sanitize_web_snippet(raw: str) -> str:
    cleaned = _LATEX_NOISE_RE.sub(" ", raw)
    return re.sub(r"\s+", " ", cleaned).strip()


def web_story_dedup_key(url: str, title: str) -> str:
    parsed = urlparse(url)
    parts = [seg for seg in parsed.path.split("/") if seg]
    if parts:
        slug = re.sub(r"[^a-z0-9-]+", "", parts[-1].lower())
        if len(slug) >= 12:
            return f"slug:{slug}"
    return f"title:{re.sub(r'[^a-z0-9\u4e00-\u9fff]+', '', title.lower())[:48]}"


def append_web_sources(
    cards: list[ResearchEvidenceCard],
    provenance: list[ResearchProvenanceEntry],
    web_snippets: list[dict[str, str]],
    web_prov: list[ResearchProvenanceEntry],
    *,
    now: datetime,
    language: str,
) -> None:
    provenance.extend(web_prov)
    if web_snippets:
        cards.append(
            ResearchEvidenceCard(
                card_id="ev_web_sources",
                kind="web_evidence",
                title=localize("research.service.web.title", language),
                summary=localize(
                    "research.service.web.summary",
                    language,
                    count=len(web_snippets),
                ),
                as_of=now,
                source_label=localize("research.service.web.source_label", language),
                facts=[
                    f"{s['title']} ({s['published_at']}): {s['snippet'][:140]}"
                    for s in web_snippets
                ],
            )
        )
