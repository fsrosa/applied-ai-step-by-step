# Todo: Lesson `multi-agent-supervisor-mcp`

## Preparation
- [ ] Grill open questions in `spec.md` §14; set `state: confirmed`.
- [ ] Confirm lab CRs LCR-4 (slices) and LCR-5 (lifespan) are accepted; they block this lesson.
- [ ] Verify `mcp` 2.3.x APIs: `FastMCP`, `@mcp.tool()`, `mcp.run(transport="stdio")`, `stdio_client`, `ClientSession.initialize/list_tools/call_tool`.
- [ ] Verify `langchain-mcp-adapters` 0.3.x `load_mcp_tools(session)` keeps one session; confirm `MultiServerMCPClient.get_tools()` default behaviour (session per call) so the narrative claim is accurate.
- [ ] Verify `langchain.agents.create_agent` signature (LangChain ≥ 1.0) and `@tool(name, description=...)`.
- [ ] Check prefix caching and `parallel_tool_calls=False` on `chat-small` (doctor probe, shared with lesson 6).
- [ ] `lab datasets fetch|lock multi-agent-supervisor-mcp` at commit `fe0c8e65cfcd8462bd33c86e35f21addc84ca82b` (zip + `db/train_db.json`).

## Implementation Steps (Inside-Out)
- [ ] 1. Layer 1: `goals.py` (eligibility, request rewrite, strata) with tests on real goals; assert 110/369 counts.
- [ ] 2. Layer 1: `db.py` + `tools.py` (search, get, stateless booking refs, normalization table) with tests.
- [ ] 3. Layer 1: `scoring.py` (venue, booking, reqt checks per domain) + `metrics.py` (pooled tool p50) with tests.
- [ ] 4. Layer 3: `servers/*.py` FastMCP wrappers; schema-equality test vs in-process tools; persistent-session test.
- [ ] 5. Layer 3: `resources.py` prepare lifespan (DB load + 4 sessions).
- [ ] 6. Layer 2: `agents.py` (single, workers, supervisor, handoff tool, triage router) with FakeGateway tests.
- [ ] 7. Layer 2: `variants.py` + `LESSON` with slices; registry entry.
- [ ] 8. `scenes.py` + `narrative.py` per `narrative.md`; `CLAIMS` C1–C7; badge length asserts.
- [ ] 9. Fixtures (4 goals + DB rows + `ATTRIBUTION.md`), recorded results, `test_build_lesson`.

## Live runs
- [ ] `lab doctor` green.
- [ ] Probe `--variants single_mcp,supervisor --sample 2 --max-usd 0.05`; set n per spec §8.3; note in provenance.
- [ ] Full run `lab run multi-agent-supervisor-mcp --sample <n> --max-usd 0.50 --record-cassettes`.
- [ ] `lab report`: CIs per slice, misroute rate, tool p50 per variant, transport errors.
- [ ] `lab export multi-agent-supervisor-mcp`.

## Verification & Polish
- [ ] `make lab-check`, `make contract-check`.
- [ ] Verify all scenarios in `scenarios.md`.
- [ ] Site preview: MCP server move animation between steps 2→3 reads clearly; group boxes do not overlap.
- [ ] Run /review-wap; `lab publish` after human acceptance.
