"""Provenance stays auditable: pinned dataset revisions and upstream model ids."""

from __future__ import annotations

import json

from conftest import TODAY, Data, minimal_lesson_data

from lesson_contract import DatasetRef, Lesson, canonical_json, is_canonical
from lesson_contract.schema_gen import build_schemas


def test_a_dataset_can_pin_the_exact_revision_used() -> None:
    data = minimal_lesson_data()
    data["provenance"]["datasets"][0]["revision"] = "61fc0608cfd831fcfbbaa676ebdfef0ed963eeda"
    lesson = Lesson.model_validate(data, context={"today": TODAY})
    assert lesson.provenance.datasets[0].revision == "61fc0608cfd831fcfbbaa676ebdfef0ed963eeda"


def test_an_unpinned_dataset_is_written_with_an_explicit_null_revision() -> None:
    dataset = DatasetRef(name="BFCL v3", url="https://example.org/bfcl", license="Apache-2.0")
    assert dataset.revision is None
    assert '"revision": null' in canonical_json(dataset)


def test_files_written_before_revision_existed_still_load_and_fmt_adds_the_key() -> None:
    data: Data = minimal_lesson_data()
    del data["provenance"]["datasets"][0]["revision"]
    old_file = json.dumps(data, indent=2)
    lesson = Lesson.model_validate_json(old_file, context={"today": TODAY})
    assert lesson.provenance.datasets[0].revision is None
    assert not is_canonical(old_file, lesson)


def test_model_names_are_documented_as_upstream_ids_not_gateway_aliases() -> None:
    schema = json.loads(build_schemas()["lesson.schema.json"])
    name = schema["$defs"]["ModelRef"]["properties"]["name"]["description"]
    role = schema["$defs"]["ModelRef"]["properties"]["role"]["description"]
    assert "upstream model id" in name.lower()
    assert "not the gateway alias" in name
    assert "alias" in role
