import datetime as dt

import pytest

from lab.domain.hashing import config_hash, request_hash
from lab.domain.opencode_go import (
    looks_like_quota_error,
    parse_usage,
    prepare_session,
    sample_session,
)
from lab.domain.surcharge import active_window, first_overlap
from lab.domain.types import ChatRequest, Message, SurchargeWindow
from tests.builders import config

# Recorded from GET https://opencode.ai/inference/go/v1/usage on 2026-11-30.
USAGE_OK = {
    "usage": {
        "rolling": {"status": "ok", "percent": 0, "resetsAt": "2026-11-30T20:23:49.000Z"},
        "weekly": {"status": "ok", "percent": 0, "resetsAt": "2026-12-07T00:00:00.000Z"},
        "monthly": {"status": "ok", "percent": 0, "resetsAt": "2026-12-30T15:21:27.000Z"},
    }
}

DEEPSEEK_2X = SurchargeWindow(
    days="mon-fri",
    utc=("01:00-04:00", "06:00-10:00"),
    factor=2.0,
    models=("deepseek-v4.1-flash",),
)


def utc(day: int, hour: int, minute: int = 0) -> dt.datetime:
    return dt.datetime(2026, 11, day, hour, minute, tzinfo=dt.UTC)  # Nov 30 2026 is a Monday


class TestSessions:
    def test_every_call_of_a_sample_shares_one_session(self) -> None:
        assert sample_session("rag", "0123456789abcdef", "q1") == "lab-rag-0123456789ab-q1"

    def test_unsafe_sample_ids_are_made_header_safe(self) -> None:
        session = sample_session("rag", "0123456789abcdef", "pubmed/123 é?")
        assert session == "lab-rag-0123456789ab-pubmed_123"

    def test_prepare_session_names_the_prepare_version(self) -> None:
        assert prepare_session("capstone-document-qa", "2") == "lab-capstone-document-qa-prepare-2"

    def test_session_is_not_part_of_the_cache_key(self) -> None:
        base = ChatRequest(
            role="generator", alias="chat-small", messages=(Message(role="user", content="hi"),)
        )
        assert request_hash(base) == request_hash(base.model_copy(update={"session": "lab-x"}))


class TestHashStability:
    def test_default_config_hash_is_unchanged_by_additive_fields(self) -> None:
        assert config_hash(config()) == "b303fd93821ef493"

    def test_default_request_hash_is_unchanged(self) -> None:
        req = ChatRequest(
            role="generator", alias="chat-small", messages=(Message(role="user", content="hi"),)
        )
        assert request_hash(req) == "38539dc9e06895a7dee1a9f4"

    def test_alias_extras_change_the_config_hash(self) -> None:
        extras = {"chat-small": {"reasoning_effort": "none"}}
        assert config_hash(config(alias_extras=extras)) != config_hash(config())


class TestUsage:
    def test_recorded_usage_parses_into_three_windows_in_order(self) -> None:
        usage = parse_usage(USAGE_OK)
        assert [w.name for w in usage.windows] == ["rolling", "weekly", "monthly"]
        assert usage.exhausted() is None
        assert usage.windows[0].resets_at == dt.datetime(2026, 11, 30, 20, 23, 49, tzinfo=dt.UTC)

    def test_a_rate_limited_window_is_exhausted(self) -> None:
        body = {
            "usage": {
                "rolling": {"status": "rate-limited", "percent": 100, "resetsAt": None},
                "weekly": {"status": "ok", "percent": 41},
            }
        }
        exhausted = parse_usage(body).exhausted()
        assert exhausted is not None and exhausted.name == "rolling"
        assert "rate-limited" in exhausted.describe()

    def test_windows_above_80_percent_are_near_the_limit(self) -> None:
        body = {"usage": {"rolling": {"status": "ok", "percent": 85}, "weekly": {"percent": 10}}}
        assert [w.name for w in parse_usage(body).near_limit()] == ["rolling"]

    def test_a_payload_without_usage_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="usage"):
            parse_usage({"error": "unauthorized"})


class TestQuotaError:
    @pytest.mark.parametrize(
        "body",
        [
            '{"error": {"message": "OpenCode Go usage limit reached, resets at 20:23"}}',
            '{"error": {"message": "subscription is rate-limited"}}',
        ],
    )
    def test_go_allowance_429_is_a_quota_error(self, body: str) -> None:
        assert looks_like_quota_error(429, body)

    def test_ordinary_rate_limit_is_not_a_quota_error(self) -> None:
        assert not looks_like_quota_error(429, '{"error": {"message": "Rate limit, slow down"}}')
        assert not looks_like_quota_error(500, "usage limit")


class TestSurchargeWindows:
    def test_weekday_morning_falls_in_the_deepseek_window(self) -> None:
        assert active_window(utc(30, 7), [DEEPSEEK_2X], {"deepseek-v4.1-flash"}) is DEEPSEEK_2X

    def test_afternoon_and_the_gap_between_spans_are_outside(self) -> None:
        models = {"deepseek-v4.1-flash"}
        assert active_window(utc(30, 14), [DEEPSEEK_2X], models) is None
        assert active_window(utc(30, 4, 30), [DEEPSEEK_2X], models) is None
        assert active_window(utc(30, 10), [DEEPSEEK_2X], models) is None  # end exclusive

    def test_weekends_are_outside(self) -> None:
        assert active_window(utc(29, 7), [DEEPSEEK_2X], {"deepseek-v4.1-flash"}) is None

    def test_a_window_for_another_model_does_not_apply(self) -> None:
        assert active_window(utc(30, 7), [DEEPSEEK_2X], {"gpt-6-luna"}) is None

    def test_a_run_projected_into_a_window_overlaps_it(self) -> None:
        models = {"deepseek-v4.1-flash"}
        assert first_overlap(utc(30, 5), utc(30, 6, 30), [DEEPSEEK_2X], models) is DEEPSEEK_2X
        assert first_overlap(utc(30, 4), utc(30, 5, 59), [DEEPSEEK_2X], models) is None

    def test_other_timezones_are_converted_to_utc(self) -> None:
        brt = dt.timezone(dt.timedelta(hours=-3))
        at_7_utc = dt.datetime(2026, 11, 30, 4, 0, tzinfo=brt)
        assert active_window(at_7_utc, [DEEPSEEK_2X], {"deepseek-v4.1-flash"}) is DEEPSEEK_2X

    def test_bad_window_specs_fail_at_load(self) -> None:
        with pytest.raises(ValueError, match="day spec"):
            SurchargeWindow(days="weekdays", utc=("01:00-04:00",), factor=2)
        with pytest.raises(ValueError, match="end after"):
            SurchargeWindow(utc=("10:00-06:00",), factor=2)
