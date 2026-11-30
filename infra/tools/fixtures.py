"""Smoke-test inputs (spec §4.3). Deterministic and public; the rerank set is the LiteLLM docs example."""

RERANK_QUERY = "What is the capital of the United States?"
RERANK_DOCUMENTS = [
    "Carson City is the capital city of the American state of Nevada.",
    "The Commonwealth of the Northern Mariana Islands is a group of islands in the Pacific Ocean. "
    "Its capital is Saipan.",
    "Washington, D.C. is the capital of the United States.",
    "Capital punishment has existed in the United States since before it was a country.",
]
RERANK_EXPECTED_TOP = 2

CHAT_MESSAGES = [
    {"role": "system", "content": "Reply with exactly the word: pong"},
    {"role": "user", "content": "ping"},
]
CHAT_PARAMS = {"max_tokens": 5, "temperature": 0}
SMOKE_TAG = "infra-smoke"

EMBED_INPUTS = ["pgvector stores embeddings", "Langfuse stores traces"]
EMBED_DIMS = 1024
EMBED_MAX_COSINE = 0.99

TRACE_TIMEOUT_S = 90
TRACE_POLL_S = 3
