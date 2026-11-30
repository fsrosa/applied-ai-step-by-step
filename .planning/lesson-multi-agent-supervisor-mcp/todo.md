# Todo: Lesson `multi-agent-supervisor-mcp`

## Preparation
- [x] Grilled in wave 2 (`.planning/review-wave2.md`); spec §14 resolved; `state: confirmed`.
- [ ] Lab extensions merged (`.planning/lab-extensions/`): blocking EXT-24, EXT-1, EXT-6, EXT-7, EXT-11, EXT-21 `agents`; also EXT-10, EXT-19, EXT-20. Infra INF-1 (reasoning off).
- [ ] Pre-flight: the pinned zip URL serves the archive (not a Git LFS pointer); record the SPDX id from the GitHub license API.
- [ ] Verify `mcp` 2.3.x APIs: `FastMCP`, `@mcp.tool()`, `mcp.run(transport="stdio")`, `stdio_client`, `ClientSession.initialize/list_tools/call_tool`.
- [ ] Verify `langchain-mcp-adapters` 0.3.x `load_mcp_tools(session)` keeps one session; confirm `MultiServerMCPClient.get_tools()` default behaviour (session per call) so the narrative claim is accurate.
- [ ] Verify `langchain.agents.create_agent` signature (LangChain ≥ 1.0) and `@tool(name, description=...)`.
- [ ] Check prefix caching and `parallel_tool_calls=False` on `chat-small` (doctor probe, shared with lesson 6).
- [ ] `lab datasets fetch|lock multi-agent-supervisor-mcp` at commit `fe0c8e65cfcd8462bd33c86e35f21addc84ca82b` (zip + `db/train_db.json`).

## Implementation Steps (Inside-Out)
- [ ] 1. Layer 1: `goals.py` (eligibility, request rewrite, strata) with tests on real goals; assert 110/369 counts.
- [ ] 2. Layer 1: `db.py` + `tools.py` (search, get, stateless booking refs, normalization table) with tests.
- [ ] 3. Layer 1: `scoring.py` (venue, booking, reqt checks per domain) + `metrics.py` (`stage_latency_p("tool", 50, pooled=True)`) with tests.
- [ ] 4. Layer 3: `servers/*.py` FastMCP wrappers; schema-equality test vs in-process tools; persistent-session test.
- [ ] 5. Layer 3: `resources.py`: `prepare` (DB load via `pctx.files`) and `lifespan` (4 sessions, closed on exit); handoff tools tagged `lab_stage="handoff"`.
- [ ] 6. Layer 2: `agents.py` (single, workers, supervisor, handoff tool, triage router) with FakeGateway tests.
- [ ] 7. Layer 2: `variants.py` + `LESSON` with slices; registry entry.
- [ ] 8. `scenes.py` + `narrative.py` per `narrative.md`; `CLAIMS` C1–C7; badge length asserts.
- [ ] 9. Fixtures (4 goals + DB rows + `ATTRIBUTION.md`), recorded results, `test_build_lesson`.

## Live runs
- [ ] `lab doctor` green.
- [ ] Probe `lab run multi-agent-supervisor-mcp --variant single_mcp --variant supervisor --sample 2 --max-usd 0.05`; set n per spec §8.3; note in provenance.
- [ ] Full run `lab run multi-agent-supervisor-mcp --sample <n> --max-usd 0.50 --record-cassettes`.
- [ ] `lab report`: CIs per slice, misroute rate, tool p50 per variant, transport errors.
- [ ] `lab export multi-agent-supervisor-mcp`.

## Verification & Polish
- [ ] `make lab-check`, `make contract-check`.
- [ ] Verify all scenarios in `scenarios.md`.
- [ ] Site preview: MCP server move animation between steps 2→3 reads clearly; group boxes do not overlap.
- [ ] Run /review-wap; `lab publish` after human acceptance.
