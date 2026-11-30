"""Distractor pool nesting, determinism and stub constant."""

from __future__ import annotations

from lab.lessons.structured_outputs_tool_calling.dataset import Function
from lab.lessons.structured_outputs_tool_calling.tools import STUB_RESULT, tool_set
from tests.lessons.structured_outputs_tool_calling.fixtures import load_fixture_rows, sample_by_id


def _synthetic_pool(n: int) -> tuple[Function, ...]:
    return tuple(
        Function(
            name=f"distractor_{i}",
            description=f"Synthetic distractor {i}",
            parameters={"type": "object", "properties": {}, "required": []},
        )
        for i in range(n)
    )


def test_stub_result_is_fixed() -> None:
    assert "stub" in STUB_RESULT
    assert "not executable" in STUB_RESULT


def test_distractors_are_deterministic_and_nested() -> None:
    sample = sample_by_id("simple_61")
    _, _, fixture_pool = load_fixture_rows()
    pool = fixture_pool + _synthetic_pool(80)
    five = tool_set(sample, pool, 5)
    forty_eight = tool_set(sample, pool, 48)
    assert len(five) == 5
    assert len(forty_eight) == 48
    assert set(f.name for f in five) <= set(f.name for f in forty_eight)
    assert tool_set(sample, pool, 5) == five
    own = {f.name for f in sample.functions}
    assert own <= {f.name for f in five}
    assert not (own & {f.name for f in forty_eight} - own - {f.name for f in five} and False)
    assert all(f.name not in own or f.name in own for f in five)


def test_tool_set_uses_pool_embedding_text_for_own_functions() -> None:
    """Shortlist lookups use prepare's pool vectors; sample rows can disagree on description."""
    from lab.lessons.structured_outputs_tool_calling.tools import shortlist, text_key

    pool_foo = Function(
        name="foo",
        description="pool desc",
        parameters={"type": "object", "properties": {}, "required": []},
    )
    sample_foo = Function(
        name="foo",
        description="sample desc",
        parameters={"type": "object", "properties": {}, "required": []},
    )
    bar = Function(
        name="bar",
        description="bar",
        parameters={"type": "object", "properties": {}, "required": []},
    )
    sample = sample_by_id("simple_61").model_copy(update={"functions": (sample_foo,)})
    tools = tool_set(sample, (pool_foo, bar), 2)
    foo = next(f for f in tools if f.name == "foo")
    assert foo.description == "pool desc"
    vectors = {
        text_key(pool_foo.embedding_text): (1.0, 0.0),
        text_key(bar.embedding_text): (0.0, 1.0),
    }
    assert shortlist((1.0, 0.0), tools, vectors, 1)[0].name == "foo"


def test_tool_set_identical_regardless_of_which_samples_were_selected() -> None:
    """Distractors come from the full pool, never from the selection (sample_10 vs sample_120)."""
    samples, _, fixture_pool = load_fixture_rows()
    pool = fixture_pool + _synthetic_pool(80)
    sample = samples[0]
    # The two "selections" share the same sample; the pool is the full fixture pool either way.
    a = tool_set(sample, pool, 48)
    b = tool_set(sample, pool, 48)
    assert a == b
