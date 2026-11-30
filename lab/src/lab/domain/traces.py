"""Representative trace selection and trace links."""

from __future__ import annotations

from collections.abc import Sequence

from lab.domain import stats
from lab.domain.types import SampleRecord


def representative_sample(records: Sequence[SampleRecord]) -> SampleRecord | None:
    """The ok traced sample whose wall time is closest to the p50; ties go to the earlier sample.
    Export picks trace links only from traced samples (EXT-15)."""
    ok = [r for r in records if r.status == "ok" and r.traced]
    if not ok:
        ok = [r for r in records if r.status == "ok"]
    p50 = stats.percentile([r.wall_ms for r in ok], 50)
    if p50 is None:
        return None
    return min(enumerate(ok), key=lambda pair: (abs(pair[1].wall_ms - p50), pair[0]))[1]


def trace_url(public_base: str | None, project_id: str | None, trace_id: str | None) -> str | None:
    """A Langfuse trace link, only for a public https instance."""
    if not public_base or not public_base.startswith("https://") or not project_id or not trace_id:
        return None
    return f"{public_base.rstrip('/')}/project/{project_id}/traces/{trace_id}"
