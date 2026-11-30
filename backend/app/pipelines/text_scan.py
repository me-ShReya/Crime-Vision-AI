"""Pasted-text ingest: deterministic extraction plus a local grounded summary.

Free-form notes are stored as immutable DOC evidence. This module extracts
reviewable structure and asks the local Qwen model for a conservative summary;
it never resolves a person's identity or asserts that a crime occurred.
"""

from __future__ import annotations

import json
import re
from collections import Counter

from ..config import settings
from .base import ModuleResult, stopwatch
from .context import PipelineContext
from .local_models import chat_complete

MODEL_NAME = "qwen2.5-0.5b-instruct + deterministic-extractor"
PROVENANCE = "pretrained:Qwen/Qwen2.5-0.5B-Instruct@apache-2.0; heuristic:extraction"

LIMITATIONS = [
    "Named-entity extraction is pattern-based and will miss names without markers.",
    "The local LLM summary is decision support and may omit or misstate detail.",
    "Qwen supports 29+ languages; extraction rules are strongest for Latin script.",
    "No person is identified and no criminal-record lookup is performed.",
]

TIME_RE = re.compile(
    r"\b(?:\d{1,2}:\d{2}(?::\d{2})?|\d{1,2}\s*(?:am|pm)|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})\b",
    re.IGNORECASE,
)
EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
PHONE_RE = re.compile(r"\b(?:\+\d{1,3}[ -]?)?(?:\d[ -]?){7,13}\d\b")
WORD_RE = re.compile(r"[\w\u0900-\u097f\u4e00-\u9fff\u0600-\u06ff]{3,}", re.UNICODE)

STOPWORDS = {
    "the", "and", "was", "that", "this", "with", "from", "have", "has", "had",
    "were", "are", "for", "not", "but", "you", "your", "its", "they", "them",
    "their", "our", "out", "into", "about", "after", "before", "there", "here",
    "which", "what", "when", "where", "who", "how", "all", "any", "can", "has",
    "been", "being", "would", "could", "should", "will", "just", "also", "than",
    "then", "over", "under", "only", "very", "more", "most", "some", "such",
}


def _language_hint(text: str) -> str:
    counts = {
        "Latin": len(re.findall(r"[A-Za-z]", text)),
        "Devanagari": len(re.findall(r"[\u0900-\u097f]", text)),
        "CJK": len(re.findall(r"[\u4e00-\u9fff]", text)),
        "Arabic": len(re.findall(r"[\u0600-\u06ff]", text)),
        "Cyrillic": len(re.findall(r"[\u0400-\u04ff]", text)),
    }
    best = max(counts, key=counts.get)
    return best if counts[best] else "unknown"


def run(ctx: PipelineContext) -> ModuleResult:
    result = ModuleResult(
        module="text_scan",
        label="",
        confidence=None,
        model_name=MODEL_NAME,
        provenance=PROVENANCE,
        limitations=list(LIMITATIONS),
    )

    with stopwatch(result):
        raw = ctx.path.read_text(encoding="utf-8", errors="replace")
        truncated = len(raw) > settings.text_max_chars
        text = raw[: settings.text_max_chars]

        times = sorted(set(match.group(0) for match in TIME_RE.finditer(text)))[:100]
        emails = sorted(set(match.group(0) for match in EMAIL_RE.finditer(text)))[:50]
        phones = sorted(set(match.group(0) for match in PHONE_RE.finditer(text)))[:50]
        words = [
            word.lower()
            for word in WORD_RE.findall(text)
            if word.lower() not in STOPWORDS
        ]
        keywords = [word for word, _count in Counter(words).most_common(20)]

        summary = chat_complete(
            question=(
                "Summarise this text neutrally. List only explicit observations, "
                "time references, and open questions. Do not name people or "
                "draw conclusions about guilt."
            ),
            context=f"Pasted note from {ctx.filename}:\n{text}",
        )

        payload = {
            "disclaimer": "Decision support only. Summaries require human verification.",
            "source": ctx.filename,
            "language_hint": _language_hint(text),
            "char_count": len(text),
            "line_count": text.count("\n") + 1,
            "truncated": truncated,
            "summary": summary,
            "keywords": keywords,
            "time_references": times,
            "email_like": emails,
            "phone_like": phones,
        }
        json_path = ctx.artifact("text_scan.json")
        json_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        ctx.register(result, json_path.name, "json", "Extracted text structure")

        md_path = ctx.artifact("text_scan.md")
        md_lines = [
            "# Pasted-text review",
            "",
            "Decision support only. Summaries require human verification.",
            "",
            f"Source: {ctx.filename}",
            f"Language hint: {payload['language_hint']}",
            "",
            "## Neutral summary",
            "",
            summary,
            "",
            "## Time references",
            "",
            ", ".join(times) or "none",
            "",
            "## Keywords",
            "",
            ", ".join(keywords) or "none",
            "",
            "## Pattern matches",
            "",
            f"Email-like: {', '.join(emails) or 'none'}",
            "",
            f"Phone-like: {', '.join(phones) or 'none'}",
        ]
        md_path.write_text("\n".join(md_lines), encoding="utf-8")
        ctx.register(result, md_path.name, "document", "Readable text review")

        result.label = "TEXT_SUMMARISED"
        result.inputs = {"filename": ctx.filename, "characters": len(text)}
        result.outputs = payload
        if truncated:
            result.warnings.append(
                f"Only the first {settings.text_max_chars} characters were analysed."
            )

    return result
