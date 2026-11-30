# Todo: Lesson `multi-agent-supervisor-mcp`

## Preparation
- [x] Grilled in wave 2 (`.planning/review-wave2.md`); spec §14 resolved; `state: confirmed`.
- [x] Lab extensions merged (`.planning/lab-extensions/`): blocking EXT-24, EXT-1, EXT-6, EXT-7, EXT-11, EXT-21 `agents`; also EXT-10, EXT-19, EXT-20. Infra INF-1 (reasoning off).
- [x] Pre-flight: SPDX MIT recorded in `DatasetInfo.license_override`; zip must start with `PK` (loader refuses LFS pointers).
- [x] Verify `mcp` 2.3.x APIs: `MCPServer` (FastMCP renamed), `@mcp.tool()` / `add_tool`, `mcp.run(transport="stdio")`, `stdio_client`, `ClientSession`.
- [x] `langchain-mcp-adapters` 0.3.x imports removed `mcp.server.fastmcp` under mcp 2.3 — lesson uses local `mcp_tools.load_session_tools(session)` instead; narrative notes this.
- [x] Verify `langchain.agents.create_agent` + `ModelCallLimitMiddleware` for turn budgets.
- [ ] Check prefix caching and `parallel_tool_calls=False` on `chat-small` (doctor probe, shared with lesson 6) — live.
- [ ] `lab datasets fetch|lock multi-agent-supervisor-mcp` at commit `fe0c8e65cfcd8462bd33c86e35f21addc84ca82b` (zip + `db/train_db.json`).

## Implementation Steps (Inside-Out)
- [x] 1. Layer 1: `goals.py` (eligibility, request rewrite, strata; invalid bookings ignored) with tests.
- [x] 2. Layer 1: `db.py` + `tools.py` with tests.
- [x] 3. Layer 1: `scoring.py` + `metrics.py` with tests.
- [x] 4. Layer 3: `servers/*.py` MCPServer wrappers; schema-equality + persistent-session tests.
- [x] 5. Layer 3: `resources.py`: `prepare` + `lifespan` (4 sessions); handoffs tagged `lab_stage="handoff"`.
- [x] 6. Layer 2: `agents.py` with FakeGateway offline tests.
- [x] 7. Layer 2: `variants.py` + `LESSON` with slices; registry entry.
- [x] 8. `scenes.py` + `narrative.py` per `narrative.md`; `CLAIMS` C1–C7; badge length asserts.
- [x] 9. Fixtures (4 goals + DB rows + `ATTRIBUTION.md`), `test_build_lesson`.

## Live runs
- [ ] `lab doctor` green.
- [ ] Probe `lab run multi-agent-supervisor-mcp --variant single_mcp --variant supervisor --sample 2 --max-usd 0.05`; set n per spec §8.3; note in provenance.
- [ ] Full run `lab run multi-agent-supervisor-mcp --sample <n> --max-usd 0.50 --record-cassettes`.
- [ ] `lab report`: CIs per slice, misroute rate, tool p50 per variant, transport errors.
- [ ] `lab export multi-agent-supervisor-mcp`.

## Verification & Polish
- [x] Package ruff clean; lesson tests 23 passed.
- [ ] `make lab-check`, `make contract-check` (orchestrator / after live export).
- [ ] Verify all scenarios in `scenarios.md` against live numbers.
- [ ] Site preview: MCP server move animation between steps 2→3 reads clearly; group boxes do not overlap.
- [ ] Run /review-wap; `lab publish` after human acceptance.
