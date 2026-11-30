# Scenarios: Self-Hosted Infra

Actors: the **author** (runs the lab locally, later on a VPS), the **lab** (Python code calling the gateway, the database and Langfuse), and a **reader** (opens a public trace link from a lesson).

---

## Scenario 1: First start on a clean machine, before the LLM key exists
**Given:** Docker is running with ≥ 10 GiB memory, `.env` was copied from `.env.example` unchanged (`OPENCODE_API_KEY` empty), and `infra/data/` does not exist.
**When:** The author runs `make infra-up`, then `make infra-smoke`.
**Then:** Every service reports healthy. The Langfuse UI at `http://localhost:3000` accepts the admin email/password from `.env` with no signup or onboarding. The org `applied-ai` and project `lab` already exist, and the API keys in `.env` work. Smoke passes every non-LLM check and ends with a banner saying the LLM checks were skipped because `OPENCODE_API_KEY` is empty, plus how to fix it. Exit code 0.

### Acceptance Criteria
- [x] `docker compose ps` shows all 10 long-running services `healthy`; the one-shot permissions job exited 0. *(verified 2026-11-30: 10 healthy; one-shots `init-perms` and `tei-model-fetch` exited 0)*
- [x] No UI clicks were needed to get working Langfuse API keys. *(verified 2026-11-30: org `applied-ai`, project `lab`, keys from `.env`; UI credential login returns a session)*
- [x] The smoke output lists `llm.chat`, `llm.embed`, `llm.trace_in_langfuse`, `llm.cache_opt_in` and `llm.fallback_demo` as `SKIP` with reason "OPENCODE_API_KEY not set".
- [x] `rerank.via_gateway` and `langfuse.ingest_roundtrip` PASS without the key.
- [x] A cold start (image pull + reranker model download) finishes within the `--wait` timeout (10 min), and the time is recorded in `infra/README.md`. *(verified 2026-11-30: measured in parts, about 3 min: pulls ≈ 100 s, model fetch 48 s, healthy ≈ 20 s. The first attempt OOM-looped TEI, fixed by `tei-model-fetch`)*

---

## Scenario 2: The author adds the LLM key and verifies end to end
**Given:** Scenario 1 passed; the author pastes a valid key into `OPENCODE_API_KEY` and restarts the gateway (`make infra-up` is enough).
**When:** The author runs `make infra-smoke`.
**Then:** One short chat call through `chat-small` and one embedding call through `embed` succeed, both with token usage and a non-zero cost. Within 90 seconds the chat call is visible in Langfuse as a generation inside the trace the smoke test started, tagged `infra-smoke`. The total spend of the run is under $0.001.

### Acceptance Criteria
- [ ] The chat reply is non-empty, usage tokens > 0, and the gateway reports a cost > 0.
- [ ] The embedding returns 2 vectors of 1024 numbers that are not identical.
- [ ] The trace is found by its id in Langfuse, with the model alias and upstream model visible.
- [ ] An expired or invalid key makes smoke FAIL with "OpenCode rejected OPENCODE_API_KEY", not a stack trace.

---

## Scenario 3: Data survives a stop/start
**Given:** Scenario 2 produced at least one trace, and the lab wrote rows to the lab database.
**When:** The author runs `make infra-down` then `make infra-up`.
**Then:** The earlier trace is still in Langfuse, the lab rows are still in Postgres, and Langfuse did not create a second org, project or user.

### Acceptance Criteria
- [x] The trace from before the restart can be opened by its id.
- [x] The lab table row count is unchanged.
- [x] Langfuse shows exactly one organization and one project. *(verified 2026-11-30: 1 org, 1 project, 1 user, 1 API key in Langfuse Postgres)*

---

## Scenario 4: Full reset to a clean slate
**Given:** Infra is running with data.
**When:** The author runs `make infra-reset` and confirms, then `make infra-up`.
**Then:** All traces and lab data are gone. Langfuse re-creates the same org, project, user and keys from `.env`, so the lab works again without config changes. The downloaded reranker model is kept unless the author asks to delete it too.

### Acceptance Criteria
- [x] Without confirmation (no `CONFIRM=1`, prompt answered "no") nothing is deleted.
- [x] After reset + up, smoke passes with the same `.env`.
- [x] The reranker model is not downloaded again (by default). *(verified 2026-11-30: `tei-model-fetch: ... already cached`)*

---

## Scenario 5: A broken `.env` is caught before anything starts
**Given:** `.env` is missing `LANGFUSE_SECRET_KEY`, has a public key without the `pk-lf-` prefix, and has a `PGVECTOR_URL` pointing at port 5432.
**When:** The author runs `make infra-up`.
**Then:** No container is started. The author sees one line per problem, naming the variable and the fix. The command exits with a distinct "configuration error" code.

### Acceptance Criteria
- [x] All three problems are reported in one run, not one per attempt. *(verified 2026-11-30: exit 2)*
- [x] An empty `OPENCODE_API_KEY` is a warning only and does not block startup.
- [x] If a required host port (3000, 4000, 5433, 8080, 9090) is taken by another program, preflight says which port and stops. *(verified 2026-11-30: port 8080 held by another process: exit 2, 0 containers)*

---

## Scenario 6: Reranking works through the gateway without any LLM key
**Given:** Infra is up; `OPENCODE_API_KEY` may be empty.
**When:** The lab sends the query "What is the capital of the United States?" with four candidate sentences to the gateway's rerank alias.
**Then:** The sentence "Washington, D.C. is the capital of the United States." ranks first, with a relevance score, on CPU only.

### Acceptance Criteria
- [x] The top result is the Washington sentence. *(verified 2026-11-30: score 0.999)*
- [x] The reranker also answers directly on `localhost:8080` (the documented fallback path).
- [x] Rerank latency for 4 short documents is recorded in `infra/README.md` as a CPU baseline. *(verified 2026-11-30: 50–90 ms warm)*

---

## Scenario 7: Lesson 8 shows a fallback between models
**Given:** The key is set and the demo primary is in its default "broken" state.
**When:** The lab calls the alias `demo-broken-primary`.
**Then:** The answer arrives anyway, served by the backup model from a different family. The response shows that a fallback happened, so the lab can measure it. When the author repairs the primary (setting the demo variable to the OpenCode URL and restarting the gateway), the same call is served by the primary with zero fallbacks.

### Acceptance Criteria
- [ ] In the broken state, the response is 200 and the fallback count is ≥ 1.
- [ ] In the repaired state, the fallback count is 0.
- [ ] Calling `chat-small` while the upstream is failing returns an error and is **never** silently served by another model.

---

## Scenario 8: Lesson 8 shows the response cache, while other lessons stay uncached
**Given:** Infra is up with the key set.
**When:** The lab sends the same chat request twice with cache opt-in, then once more without opt-in.
**Then:** The second request is served from the cache: faster, marked as a cache hit, no upstream cost. The third request (no opt-in) goes upstream. Lessons that never opt in are never affected by the cache.

### Acceptance Criteria
- [ ] The second response carries the cache-hit marker; the first and third do not.
- [x] Cache memory is capped (64 MB) and old entries are evicted rather than crashing anything. *(verified 2026-11-30: `maxmemory 67108864`, `allkeys-lru`; eviction itself not exercised)*
- [ ] Langfuse tracing keeps working when the cache is full or restarted.

---

## Scenario 9: Swapping the model behind an alias needs no lab change
**Given:** Lessons call `chat-small`, `chat-large`, `judge`, `embed` and `rerank` by alias only.
**When:** The author maps `chat-small` to a different OpenCode model in the gateway config and restarts the gateway.
**Then:** The lab runs unchanged. The new upstream model id shows up both in the gateway's model info (for lesson provenance) and in Langfuse generations.

### Acceptance Criteria
- [x] The alias list returned by the gateway equals the documented list.
- [x] Model info for each alias shows the upstream model id and the configured price. *(verified 2026-11-30: `/model/info` shows `openai/<id>` and the configured prices)*
- [ ] Cost in Langfuse uses the configured price, not zero.

---

## Scenario 10: Checking status and reading logs
**Given:** Infra is running and one service is unhealthy (e.g. the reranker is still downloading its model).
**When:** The author runs `make infra-status`, then `make infra-logs SERVICE=tei-rerank`.
**Then:** Status shows each service with its health and marks the unhealthy one, without making any paid API call. The logs show that service's recent output and follow new lines.

### Acceptance Criteria
- [x] `infra-status` never calls the LLM upstream.
- [x] `infra-logs` without `SERVICE` shows all services.

---

## Scenario 11: Runs within the small-VPS memory budget
**Given:** Infra is up and one smoke run has completed.
**When:** The author takes a memory snapshot of all containers.
**Then:** Total steady memory is within the documented budget (≤ 5.5 GB), and no container is at its limit.

### Acceptance Criteria
- [x] The measured numbers per service are recorded in `infra/README.md`. *(verified 2026-11-30: 5.5 GiB total)*
- [x] No container was killed for running out of memory during the smoke run. *(verified 2026-11-30: 0 OOM kills, 0 restarts after the TEI fix)*

---

## Scenario 12: Langfuse keys in `.env` changed after the first start
**Given:** Langfuse was initialized with one key pair; the author later edits the keys in `.env`.
**When:** The author runs `make infra-smoke`.
**Then:** The Langfuse auth check fails with an explanation: Langfuse only creates keys on first start, so either reset or copy the keys from the UI into `.env`.

### Acceptance Criteria
- [x] The message names both remedies.
- [x] Every check that depends on Langfuse auth is reported as skipped due to that failure, not as separate failures.

---

## Scenario 13: Tracing is down, the gateway still serves
**Given:** The key is set; Langfuse web is stopped on purpose.
**When:** The lab calls `chat-small`.
**Then:** The call succeeds; only the trace is missing. When Langfuse comes back, new calls are traced again without restarting the gateway.

### Acceptance Criteria
- [ ] The chat call returns 200 while Langfuse is down.
- [ ] Gateway logs show a tracing export warning, not a crash.

---

## Scenario 14: The lab database is ready for vector search
**Given:** Fresh infra.
**When:** The lab connects with `PGVECTOR_URL` and creates a table with a 1024-dimension vector column (the `embed` model's size) and an HNSW index.
**Then:** Both succeed. The extension version is reported as 0.8.7.

### Acceptance Criteria
- [x] Connecting from the host on port 5433 works with the `.env` credentials. *(verified 2026-11-30: `vector(1024)` table + HNSW index + kNN via psycopg from the host; extension 0.8.7)*
- [x] Langfuse's own Postgres is not reachable from the host (no port conflict with a local Postgres on 5432). *(verified 2026-11-30: no published port)*

---

## Scenario 15 (VPS phase, later): Public trace link for a lesson reader
**Given:** Infra runs on the VPS behind HTTPS, and the lab ran a lesson against it, marking each step's trace as public.
**When:** A reader opens a step's `trace_url` from the site in a private browser window.
**Then:** The trace opens without login. The reader cannot sign up, and cannot reach the gateway, the lab database or any internal service from the internet. A nightly backup exists, and a restore onto a scratch machine brings the same trace back at the same link.

### Acceptance Criteria
- [ ] `trace_url` starts with `https://` (contract rule L20) and opens logged-out.
- [ ] Ports other than 22/80/443 are closed from outside; the gateway and the database answer only over the private tunnel.
- [ ] Preflight in VPS mode refuses to start while any local-dev default secret is still set.
- [ ] The restore drill is documented and passes once.
