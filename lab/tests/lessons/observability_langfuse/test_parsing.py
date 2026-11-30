"""Classifier JSON parsing for v1 and v2."""

from __future__ import annotations

from lab.lessons.observability_langfuse.parsing import parse_intent


def test_parse_v1_intent() -> None:
    intent, reasoning, err = parse_intent('{"intent": "card_arrival"}')
    assert intent == "card_arrival"
    assert reasoning is None
    assert err is None


def test_parse_v2_with_reasoning() -> None:
    raw = '{"reasoning": "The customer is waiting for a card.", "intent": "card_arrival"}'
    intent, reasoning, err = parse_intent(raw)
    assert intent == "card_arrival"
    assert reasoning and "waiting" in reasoning
    assert err is None


def test_parse_normalises_quirky_labels() -> None:
    intent, _, err = parse_intent('{"intent": "refund_not_showing_up"}')
    assert intent == "Refund_not_showing_up"
    assert err is None
    intent2, _, _ = parse_intent('{"intent": "reverted_card_payment"}')
    assert intent2 == "reverted_card_payment?"


def test_parse_unknown_label_kept() -> None:
    intent, _, err = parse_intent('{"intent": "totally_made_up"}')
    assert intent == "totally_made_up"
    assert err is None


def test_parse_malformed_json() -> None:
    intent, _, err = parse_intent("not json")
    assert intent is None
    assert err is not None and "JSONDecodeError" in err
