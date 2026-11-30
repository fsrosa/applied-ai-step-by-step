# Todo: Lesson `langgraph-agent-hitl`

## Preparation
- [ ] Grill open questions in `spec.md` §13; set `state: confirmed`.
- [ ] Confirm lab framework CRs LCR-5, LCR-8, LCR-10, LCR-11 are accepted (or apply workarounds) before implementation.
- [ ] Verify `langgraph` 1.2.x APIs used: `interrupt`, `Command(resume=...)`, `__interrupt__` in `ainvoke` output, `AsyncPostgresSaver.from_conn_string` + `setup()`, `search_path` via connection options.
- [ ] Verify `GatewayChatModel.bind_tools(..., parallel_tool_calls=False)` reaches the gateway and the upstream honours it (doctor probe).
- [ ] Verify prefix caching on `chat-small` through OpenCode → LiteLLM: `usage.prompt_tokens_details.cached_tokens > 0` on the second call of a repeated long prefix (doctor probe). If absent, apply the budget gate with no-cache prices.
- [ ] `lab datasets fetch|lock langgraph-agent-hitl` at commit `59a200c6d575d595120f1cb70fea53cef0632f6b`.

## Implementation Steps (Inside-Out)
- [ ] 1. Layer 1: `dataset.py` AST parser + eligibility + strata + brief wrapper, with tests on the real pinned file.
- [ ] 2. Layer 1: `store.py` (load, copy, τ-bench hash) and `retail_tools.py` (15 ports, idempotency keys on writes, MIT header), with parity tests on error strings and expected-action replay.
- [ ] 3. Layer 1: `reviewer.py`, `budget.py` (route, summary), `scoring.py` (reward, wrong write), `metrics.py`, with unit tests in business language.
- [ ] 4. Layer 2: `graph.py` (`GraphOptions`: checkpointer, approval, crash, budget), offline tests with FakeGateway for each path.
- [ ] 5. Layer 3: `crash.py`, `resources.py` (store + wiki via fetcher; Postgres saver via prepare lifespan); SQLite crash/resume integration test.
- [ ] 6. Layer 2: `variants.py` (six variants, `HitlOutput`), `__init__.py` `LESSON`, registry entry.
- [ ] 7. `scenes.py` + `narrative.py` per `narrative.md`; `CLAIMS` C1–C8; `differs` wording; label/badge length asserts.
- [ ] 8. Fixtures: 3 real tasks + store subset + `ATTRIBUTION.md`; recorded results JSONL; `test_build_lesson`.

## Live runs
- [ ] `lab doctor` green for `chat-small`, Langfuse, lab Postgres.
- [ ] Probe: `lab run langgraph-agent-hitl --variants graph_baseline --sample 2 --max-usd 0.05`; compute n with the budget-gate rule (spec §7.3); record in notes.
- [ ] Full run: `lab run langgraph-agent-hitl --sample <n> --max-usd 0.50 --record-cassettes` (≤ 5 cassettes per variant committed).
- [ ] `lab report`: check CIs, crash rate ≥ 50% on crash variants, transport error rate, cached-prompt share.
- [ ] `lab export langgraph-agent-hitl`; fix narrative wording if any claim fails (never edit numbers).

## Verification & Polish
- [ ] `make lab-check` and `make contract-check` green.
- [ ] Verify all scenarios in `scenarios.md`.
- [ ] Read the exported lesson in the site preview; check badge lengths and flow animation order.
- [ ] Run /review-wap.
- [ ] `lab publish langgraph-agent-hitl` after human acceptance.
