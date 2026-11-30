"""`lab convert`: one-off document conversion into the on-disk cache (EXT-14)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from lab.adapters.converters import CachedConverter
from lab.domain.conversion import ConversionMissing
from lab.lesson_api import LessonModule
from lab.ports import DatasetFetcher


@dataclass
class ConvertSummary:
    converted: int = 0
    cached: int = 0
    elapsed_ms: float = 0.0


async def convert_lesson(
    lesson: LessonModule[Any, Any, Any],
    fetcher: DatasetFetcher,
    converter: CachedConverter,
) -> ConvertSummary:
    if lesson.documents is None:
        raise ConversionMissing(f"lesson '{lesson.id}' has no documents() hook")
    docs = await lesson.documents(fetcher)
    summary = ConvertSummary()
    for ref in docs:
        path = await fetcher.file(ref.info, ref.filename)
        data = path.read_bytes()
        for options in ref.options:
            if not converter.missing(data, options):
                summary.cached += 1
                continue
            conversion = await converter.convert(data, filename=ref.filename, options=options)
            summary.converted += 1
            summary.elapsed_ms += conversion.elapsed_ms
    return summary
