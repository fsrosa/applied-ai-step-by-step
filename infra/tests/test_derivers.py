from __future__ import annotations

import json
from pathlib import Path

import pytest
from tools.derivers import (
    LONG_RUNNING_SERVICES,
    NO_KEY_REASON,
    NO_OPENROUTER_KEY_REASON,
    ONE_SHOT_SERVICES,
    CheckResult,
    Issue,
    alt_reply_issues,
    cache_hit_observed,
    classify_http_failure,
    cosine,
    expected_aliases,
    fallback_observed,
    guardrail_issues,
    make_traceparent,
    parse_dotenv,
    plan_checks,
    rerank_count_issues,
    rerank_order_ok,
    services_health_issues,
    slow_fallback_issues,
    summarize,
    validate_env,
    verdict_valid,
)

REPO = Path(__file__).resolve().parents[2]
CAPTURES = json.loads((Path(__file__).parent / "fixtures" / "litellm_headers.json").read_text())


@pytest.fixture
def example_env() -> dict[str, str]:
    return parse_dotenv((REPO / ".env.example").read_text())


def errors(issues: list[Issue]) -> list[Issue]:
    return [i for i in issues if i.level == "error"]


# --- parse_dotenv ---------------------------------------------------------


def test_dotenv_ignores_comments_and_blank_lines() -> None:
    assert parse_dotenv("# comment\n\nA=1\n  # indented comment\n") == {"A": "1"}


def test_dotenv_strips_matching_quotes_only() -> None:
    env = parse_dotenv('A="x y"\nB=\'z\'\nC="unbalanced\n')
    assert env == {"A": "x y", "B": "z", "C": '"unbalanced'}


def test_dotenv_keeps_equals_signs_inside_the_value() -> None:
    assert parse_dotenv("URL=postgresql://a:b@h/db?x=1")["URL"] == "postgresql://a:b@h/db?x=1"


def test_dotenv_last_duplicate_wins_and_empty_values_are_kept() -> None:
    assert parse_dotenv("A=1\nA=2\nB=\n") == {"A": "2", "B": ""}


# --- validate_env ---------------------------------------------------------


def test_example_env_is_valid_locally(example_env: dict[str, str]) -> None:
    assert errors(validate_env(example_env, "local")) == []


def test_empty_provider_keys_are_warnings_not_blockers(example_env: dict[str, str]) -> None:
    issues = validate_env(example_env, "local")
    assert [(i.level, i.var) for i in issues] == [("warning", "OPENCODE_API_KEY"), ("warning", "OPENROUTER_API_KEY")]


def test_missing_langfuse_secret_names_the_variable_and_the_fix(example_env: dict[str, str]) -> None:
    del example_env["LANGFUSE_SECRET_KEY"]
    [issue] = errors(validate_env(example_env, "local"))
    assert issue.var == "LANGFUSE_SECRET_KEY"
    assert ".env" in issue.fix


def test_public_key_without_langfuse_prefix_is_rejected(example_env: dict[str, str]) -> None:
    example_env["LANGFUSE_PUBLIC_KEY"] = "pk-local-dev"
    [issue] = errors(validate_env(example_env, "local"))
    assert issue.var == "LANGFUSE_PUBLIC_KEY"
    assert "pk-lf-" in issue.message


def test_master_key_must_look_like_an_api_key(example_env: dict[str, str]) -> None:
    example_env["LITELLM_MASTER_KEY"] = "local-dev"
    assert [i.var for i in errors(validate_env(example_env, "local"))] == ["LITELLM_MASTER_KEY"]


@pytest.mark.parametrize("key", ["0" * 63, "g" * 64, "0" * 65])
def test_encryption_key_must_be_64_hex_chars(example_env: dict[str, str], key: str) -> None:
    example_env["LANGFUSE_ENCRYPTION_KEY"] = key
    assert [i.var for i in errors(validate_env(example_env, "local"))] == ["LANGFUSE_ENCRYPTION_KEY"]


def test_lab_url_on_the_default_postgres_port_is_rejected(example_env: dict[str, str]) -> None:
    example_env["PGVECTOR_URL"] = "postgresql://lab:lab@localhost:5432/lab"
    [issue] = errors(validate_env(example_env, "local"))
    assert issue.var == "PGVECTOR_URL"
    assert "5433" in issue.message


def test_lab_url_with_other_credentials_than_the_container_is_rejected(example_env: dict[str, str]) -> None:
    example_env["LAB_POSTGRES_PASSWORD"] = "changed"
    [issue] = errors(validate_env(example_env, "local"))
    assert issue.var == "PGVECTOR_URL"
    assert "password" in issue.message


def test_sdk_and_gateway_langfuse_urls_must_agree(example_env: dict[str, str]) -> None:
    example_env["LANGFUSE_BASE_URL"] = "http://localhost:3001"
    assert [i.var for i in errors(validate_env(example_env, "local"))] == ["LANGFUSE_BASE_URL"]


def test_every_broken_setting_is_reported_in_one_run(example_env: dict[str, str]) -> None:
    del example_env["LANGFUSE_SECRET_KEY"]
    example_env["LANGFUSE_PUBLIC_KEY"] = "pk-123"
    example_env["PGVECTOR_URL"] = "postgresql://lab:lab@localhost:5432/lab"
    assert {i.var for i in errors(validate_env(example_env, "local"))} == {
        "LANGFUSE_SECRET_KEY",
        "LANGFUSE_PUBLIC_KEY",
        "PGVECTOR_URL",
    }


def test_vps_refuses_each_local_default_secret(example_env: dict[str, str]) -> None:
    example_env |= {
        "LANGFUSE_PUBLIC_URL": "https://langfuse.example.dev",
        "INFRA_DOMAIN": "example.dev",
        "ACME_EMAIL": "a@b.c",
    }
    defaults = [i for i in errors(validate_env(example_env, "vps")) if "local-dev default" in i.message]
    assert len(defaults) == 13
    assert len({i.var for i in defaults}) == 13


def test_vps_requires_https_public_url_and_domain(example_env: dict[str, str]) -> None:
    vars_ = {i.var for i in errors(validate_env(example_env, "vps"))}
    assert {"LANGFUSE_PUBLIC_URL", "INFRA_DOMAIN", "ACME_EMAIL"} <= vars_


# --- plan_checks ----------------------------------------------------------


OPENCODE_CHECKS = {
    "llm.chat",
    "llm.embed",
    "llm.trace_in_langfuse",
    "llm.cache_opt_in",
    "llm.cache_namespace",
    "llm.reasoning_off",
    "llm.guardrail_opt_in",
}
CANARY_CHECKS = {"llm.output_guard_opt_in"}
OPENROUTER_CHECKS = {"alt.chat", "alt.json_schema", "alt.tool_call", "llm.fallback_demo", "llm.slow_fallback_demo"}


def _skips(plan: list) -> dict[str, str]:
    return {c.id: c.skip_reason for c in plan if c.skip_reason}


def test_without_keys_exactly_the_llm_checks_are_planned_as_skips(example_env: dict[str, str]) -> None:
    plan = plan_checks(example_env)
    assert set(_skips(plan)) == {c.id for c in plan if c.requires_keys}
    assert set(_skips(plan)) == OPENCODE_CHECKS | CANARY_CHECKS | OPENROUTER_CHECKS


def test_each_provider_key_gates_only_its_own_checks(example_env: dict[str, str]) -> None:
    example_env |= {"OPENCODE_API_KEY": "oc-123", "L8_CANARY": "a-b-c-d-1234"}
    assert _skips(plan_checks(example_env)) == dict.fromkeys(OPENROUTER_CHECKS, NO_OPENROUTER_KEY_REASON)
    example_env |= {"OPENCODE_API_KEY": "", "OPENROUTER_API_KEY": "or-123"}
    assert _skips(plan_checks(example_env)) == dict.fromkeys(OPENCODE_CHECKS | CANARY_CHECKS, NO_KEY_REASON)


def test_output_guard_check_needs_the_canary(example_env: dict[str, str]) -> None:
    example_env |= {"OPENCODE_API_KEY": "oc-123", "OPENROUTER_API_KEY": "or-123", "L8_CANARY": ""}
    assert _skips(plan_checks(example_env)) == {"llm.output_guard_opt_in": "L8_CANARY not set"}


def test_with_both_keys_nothing_is_planned_as_skipped(example_env: dict[str, str]) -> None:
    example_env |= {"OPENCODE_API_KEY": "oc-123", "OPENROUTER_API_KEY": "or-123", "L8_CANARY": "a-b-c-d-1234"}
    assert not any(c.skip_reason for c in plan_checks(example_env))


def test_health_only_never_includes_api_or_llm_checks(example_env: dict[str, str]) -> None:
    example_env |= {"OPENCODE_API_KEY": "oc-123", "OPENROUTER_API_KEY": "or-123", "L8_CANARY": "a-b-c-d-1234"}
    plan = plan_checks(example_env, health_only=True)
    assert plan and all(c.health and not c.requires_keys for c in plan)
    assert "rerank.via_gateway" not in {c.id for c in plan}


def test_every_dependency_runs_before_its_dependents(example_env: dict[str, str]) -> None:
    seen: set[str] = set()
    for check in plan_checks(example_env):
        assert set(check.needs) <= seen, check.id
        seen.add(check.id)


def test_trace_check_depends_on_langfuse_auth(example_env: dict[str, str]) -> None:
    plan = {c.id: c for c in plan_checks(example_env)}
    assert "langfuse.auth" in plan["llm.trace_in_langfuse"].needs
    assert "langfuse.auth" in plan["langfuse.ingest_roundtrip"].needs


# --- classify_http_failure ------------------------------------------------


def test_langfuse_401_names_both_remedies() -> None:
    d = classify_http_failure("langfuse", 401, '{"message":"Invalid credentials"}')
    assert "make infra-reset" in d.fix and "UI keys" in d.fix


def test_upstream_401_blames_the_opencode_key() -> None:
    body = CAPTURES["upstream_auth_error_body"]
    assert classify_http_failure("litellm", 401, body).message == "OpenCode rejected OPENCODE_API_KEY."


def test_openrouter_401_blames_the_openrouter_key_not_opencode() -> None:
    body = CAPTURES["openrouter_no_key_error_body"]
    assert classify_http_failure("litellm", 401, body).message == "OpenRouter rejected OPENROUTER_API_KEY."


def test_missing_session_header_names_x_opencode_session() -> None:
    body = CAPTURES["missing_session_error_body"]
    d = classify_http_failure("litellm", 400, body)
    assert "x-opencode-session" in d.message and "forward_client_headers_to_llm_api" in d.fix


def test_wrong_master_key_blames_the_master_key_not_opencode() -> None:
    body = CAPTURES["master_key_error_body"]
    assert "LITELLM_MASTER_KEY" in classify_http_failure("litellm", 400, body).message


def test_unknown_alias_points_at_the_gateway_config() -> None:
    body = CAPTURES["unknown_alias_body"]
    assert "config.yaml" in classify_http_failure("litellm", 400, body).message


def test_unreachable_service_points_at_its_logs() -> None:
    assert "SERVICE=tei-rerank" in classify_http_failure("tei-rerank", None, "").fix


def test_unknown_error_truncates_the_body() -> None:
    d = classify_http_failure("litellm", 500, "x" * 1000)
    assert "HTTP 500" in d.message
    assert len(d.message) < 260


# --- make_traceparent -----------------------------------------------------


def test_traceparent_is_w3c_formatted_lowercase_hex() -> None:
    header, trace_id = make_traceparent(bytes(range(1, 17)), bytes(range(0xA0, 0xA8)))
    assert header == f"00-{trace_id}-a0a1a2a3a4a5a6a7-01"
    assert trace_id == "0102030405060708090a0b0c0d0e0f10"


@pytest.mark.parametrize(
    "trace, span", [(bytes(16), b"\x01" * 8), (b"\x01" * 16, bytes(8)), (b"\x01" * 15, b"\x01" * 8)]
)
def test_traceparent_rejects_invalid_ids(trace: bytes, span: bytes) -> None:
    with pytest.raises(ValueError):
        make_traceparent(trace, span)


# --- rerank / cache / fallback verdicts -----------------------------------


def test_rerank_verdict_on_the_real_gateway_response() -> None:
    assert rerank_order_ok(CAPTURES["rerank_gateway_results"], 2)
    assert not rerank_order_ok(CAPTURES["rerank_gateway_results"], 0)


def test_rerank_verdict_on_the_direct_tei_response() -> None:
    assert rerank_order_ok(CAPTURES["rerank_tei_results"], 2)


def test_rerank_verdict_does_not_trust_response_order() -> None:
    assert rerank_order_ok([{"index": 0, "relevance_score": 0.1}, {"index": 2, "relevance_score": 0.9}], 2)


def test_rerank_verdict_fails_on_empty_results() -> None:
    assert not rerank_order_ok([], 2)


def test_cache_hit_is_seen_only_on_the_repeat() -> None:
    miss, hit = CAPTURES["cache_miss_headers"], CAPTURES["cache_hit_headers"]
    assert cache_hit_observed(miss, hit)
    assert not cache_hit_observed(miss, miss)
    assert not cache_hit_observed(hit, hit)


def test_fallback_is_seen_when_the_backup_served() -> None:
    assert fallback_observed(CAPTURES["fallback_headers"], CAPTURES["fallback_served_alias"])


def test_request_without_opt_in_never_reads_the_cache() -> None:
    assert not cache_hit_observed(CAPTURES["cache_miss_headers"], CAPTURES["no_opt_in_headers"])


def test_no_fallback_on_a_direct_answer() -> None:
    assert not fallback_observed(CAPTURES["cache_miss_headers"], CAPTURES["fallback_served_alias"])


# --- lesson-8 gateway features ------------------------------------------------


def test_slow_fallback_needs_the_backup_and_the_timeout_wait() -> None:
    headers = {"x-litellm-attempted-fallbacks": "1", "x-litellm-model-group": "chat-small-backup"}
    assert slow_fallback_issues(headers, elapsed_s=2.4, timeout_s=2.0) == []
    assert slow_fallback_issues(headers, elapsed_s=0.3, timeout_s=2.0) == [
        "answered in 0.30 s: the primary was refused, not timed out (need >= 2.0 s)"
    ]
    assert slow_fallback_issues({"x-litellm-model-group": "demo-slow-primary"}, elapsed_s=3, timeout_s=2) == [
        "not served by chat-small-backup after a fallback (group demo-slow-primary, fallbacks 0)"
    ]


def test_guardrail_must_block_only_when_opted_in() -> None:
    assert (
        guardrail_issues(opted_in_status=400, opted_in_body='{"error":"blocked: prompt injection"}', plain_status=200)
        == []
    )
    assert guardrail_issues(opted_in_status=200, opted_in_body="{}", plain_status=200) == [
        "opted-in request was not blocked (HTTP 200)"
    ]
    assert guardrail_issues(opted_in_status=400, opted_in_body="blocked: prompt injection", plain_status=400) == [
        "request without the guardrail failed too (HTTP 400): the guardrail is not opt-in"
    ]


def test_rerank_batch_must_score_every_document() -> None:
    assert rerank_count_issues([{"index": i, "relevance_score": 0.1} for i in range(128)], 128) == []
    assert rerank_count_issues([{"index": 0, "relevance_score": 0.1}], 128) == ["1 scores for 128 documents"]


# --- OpenRouter replies -----------------------------------------------------


def test_pinned_byok_reply_without_reasoning_has_no_issues() -> None:
    assert alt_reply_issues(CAPTURES["openrouter_chat_body"]) == []


def test_reply_from_another_provider_is_flagged() -> None:
    body = CAPTURES["openrouter_chat_body"] | {"provider": "Google Vertex"}
    assert alt_reply_issues(body) == ["provider 'Google Vertex', expected 'Google AI Studio'"]


def test_reasoning_tokens_and_empty_content_are_flagged() -> None:
    body = json.loads(json.dumps(CAPTURES["openrouter_chat_body"]))
    body["usage"]["completion_tokens_details"]["reasoning_tokens"] = 122
    body["choices"][0]["message"]["content"] = ""
    assert alt_reply_issues(body) == ["empty content", "122 reasoning tokens (reasoning must be off)"]


@pytest.mark.parametrize(
    ("content", "ok"),
    [
        ('{"answer": "no"}', True),
        ('{"answer":"yes"}', True),
        ('{"answer": "maybe"}', False),
        ('{"answer": "no", "why": "x"}', False),
        ("no", False),
        ("[]", False),
    ],
)
def test_verdict_must_match_the_strict_schema(content: str, ok: bool) -> None:
    assert verdict_valid(content) is ok


def test_fallback_to_the_wrong_alias_is_not_accepted() -> None:
    assert not fallback_observed(CAPTURES["fallback_headers"], "chat-large-backup")


# --- summarize ------------------------------------------------------------


def test_all_pass_exits_zero() -> None:
    s = summarize([CheckResult("a", "pass"), CheckResult("b", "pass")])
    assert s.exit_code == 0
    assert s.lines[-1] == "All 2 checks passed."


def test_openrouter_skips_name_their_own_key() -> None:
    s = summarize([CheckResult("llm.chat", "pass"), CheckResult("alt.chat", "skip", detail=NO_OPENROUTER_KEY_REASON)])
    assert s.exit_code == 0
    assert "1 LLM checks skipped: OPENROUTER_API_KEY is empty in .env." in s.lines


def test_skips_without_key_exit_zero_with_a_banner() -> None:
    s = summarize([CheckResult("a", "pass"), CheckResult("llm.chat", "skip", detail=NO_KEY_REASON)])
    assert s.exit_code == 0
    assert "1 LLM checks skipped: OPENCODE_API_KEY is empty in .env." in s.lines
    assert "Add the missing key" in s.lines[-1]


def test_any_failure_exits_one() -> None:
    s = summarize([CheckResult("a", "pass"), CheckResult("b", "fail", detail="boom")])
    assert s.exit_code == 1
    assert "b" in s.lines[-1]


def test_preflight_errors_exit_two_and_list_every_issue() -> None:
    issues = [Issue("error", "A", "is missing", "set A"), Issue("error", "B", "is bad", "fix B")]
    s = summarize([], issues)
    assert s.exit_code == 2
    assert sum("A:" in line or "B:" in line for line in s.lines) == 2


def test_preflight_warnings_alone_do_not_block() -> None:
    s = summarize([CheckResult("a", "pass")], [Issue("warning", "OPENCODE_API_KEY", "is empty", "paste it")])
    assert s.exit_code == 0


# --- services_health_issues / cosine --------------------------------------


def _healthy_stack() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = [
        {"Service": s, "State": "running", "Health": "healthy", "ExitCode": 0} for s in LONG_RUNNING_SERVICES
    ]
    return rows + [{"Service": s, "State": "exited", "Health": "", "ExitCode": 0} for s in ONE_SHOT_SERVICES]


def test_a_fully_healthy_stack_has_no_issues() -> None:
    assert services_health_issues(_healthy_stack()) == []


def test_a_reranker_still_loading_is_named() -> None:
    rows = _healthy_stack()
    next(r for r in rows if r["Service"] == "tei-rerank")["Health"] = "starting"
    assert services_health_issues(rows) == ["tei-rerank: starting"]


def test_missing_services_and_failed_one_shots_are_reported() -> None:
    rows = [r for r in _healthy_stack() if r["Service"] != "litellm"]
    next(r for r in rows if r["Service"] == "tei-model-fetch")["ExitCode"] = 1
    assert services_health_issues(rows) == ["litellm: not created", "tei-model-fetch: exited (exit 1)"]


def test_cosine_of_identical_and_orthogonal_vectors() -> None:
    assert cosine([1.0, 2.0], [1.0, 2.0]) == pytest.approx(1.0)
    assert cosine([1.0, 0.0], [0.0, 3.0]) == 0.0
    assert cosine([0.0, 0.0], [1.0, 1.0]) == 0.0


# --- aliases --------------------------------------------------------------


def test_expected_aliases_match_the_gateway_config() -> None:
    config = (REPO / "infra" / "litellm" / "config.yaml").read_text()
    declared = {
        line.split(":", 1)[1].split("#")[0].strip()
        for line in config.splitlines()
        if line.strip().startswith("- model_name:")
    }
    assert declared == expected_aliases()
