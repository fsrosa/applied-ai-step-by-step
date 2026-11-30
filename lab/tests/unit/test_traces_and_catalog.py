from lesson_contract import Catalog

from lab.domain import issues as codes
from lab.domain.catalog_ops import set_status
from lab.domain.traces import representative_sample, trace_url
from tests.builders import sample

CATALOG = Catalog.model_validate(
    {
        "schema_version": 1,
        "tracks": [
            {
                "id": "foundations",
                "title": "Foundations",
                "lessons": [{"id": "toy-lesson", "title": "Toy lesson", "status": "coming_soon"}],
            }
        ],
    }
)


def test_representative_sample_is_the_ok_one_closest_to_the_median() -> None:
    records = [
        sample("a", wall_ms=500),
        sample("b", wall_ms=1000),
        sample("c", wall_ms=5000),
        sample("d", status="transport_error", wall_ms=1000),
    ]
    picked = representative_sample(records)
    assert picked is not None and picked.sample_id == "b"


def test_ties_go_to_the_earlier_sample() -> None:
    picked = representative_sample([sample("a", wall_ms=900), sample("b", wall_ms=1100)])
    assert picked is not None and picked.sample_id == "a"


def test_no_ok_samples_has_no_representative() -> None:
    assert representative_sample([sample("a", status="crash")]) is None


def test_trace_links_exist_only_for_a_public_https_langfuse() -> None:
    assert (
        trace_url("https://lf.example.com/", "p1", "t1")
        == "https://lf.example.com/project/p1/traces/t1"
    )
    assert trace_url("http://localhost:3000", "p1", "t1") is None
    assert trace_url(None, "p1", "t1") is None
    assert trace_url("https://lf.example.com", "p1", None) is None


def test_set_status_flips_only_the_named_lesson() -> None:
    updated, found = set_status(CATALOG, "toy-lesson", "ready")
    assert found == [] and updated is not None
    assert updated.tracks[0].lessons[0].status == "ready"


def test_unknown_lesson_is_an_issue() -> None:
    updated, [issue] = set_status(CATALOG, "nope", "ready")
    assert updated is None and issue.code == codes.UNKNOWN_LESSON
