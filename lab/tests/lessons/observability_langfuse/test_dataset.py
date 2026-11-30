"""Label normalisation and fixture loading."""

from __future__ import annotations

from lab.lessons.observability_langfuse.dataset import (
    LABEL_NAMES,
    normalize_label,
    parse_rows,
)
from tests.lessons.observability_langfuse.fixtures import load_fixture_samples


def test_label_names_cover_77_intents() -> None:
    assert len(LABEL_NAMES) == 77
    assert LABEL_NAMES[11] == "card_arrival"
    assert LABEL_NAMES[51] == "Refund_not_showing_up"
    assert LABEL_NAMES[53] == "reverted_card_payment?"


def test_normalize_label_quirks() -> None:
    assert normalize_label("Refund_not_showing_up") == "Refund_not_showing_up"
    assert normalize_label("refund_not_showing_up") == "Refund_not_showing_up"
    assert normalize_label("reverted_card_payment?") == "reverted_card_payment?"
    assert normalize_label("reverted_card_payment") == "reverted_card_payment?"
    assert normalize_label("not_a_real_intent") == "not_a_real_intent"


def test_fixture_loader_ids_and_strata() -> None:
    samples = load_fixture_samples()
    assert len(samples) == 10
    assert samples[0].id == "test-0"
    assert samples[0].label == "card_arrival"
    assert samples[0].stratum == "card_arrival"
    assert samples[2].label == "Refund_not_showing_up"
    assert samples[3].label == "reverted_card_payment?"


def test_parse_rows_from_integer_labels() -> None:
    rows = [{"text": "waiting on my card", "label": 11}]
    samples = parse_rows(rows)
    assert samples[0].label == "card_arrival"
    assert samples[0].id == "test-0"
