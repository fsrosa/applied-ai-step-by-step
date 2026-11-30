"""Model id normalisation."""

from __future__ import annotations

# LiteLLM provider prefixes that `/model/info` puts in front of the upstream id.
PROVIDER_PREFIXES = frozenset(
    {
        "openai",
        "azure",
        "anthropic",
        "bedrock",
        "cohere",
        "deepseek",
        "gemini",
        "groq",
        "hosted_vllm",
        "huggingface",
        "mistral",
        "ollama",
        "openrouter",
        "text-completion-openai",
        "together_ai",
        "vertex_ai",
        "voyage",
        "xai",
    }
)


def upstream_id(litellm_model: str) -> str:
    """`openai/deepseek-v4.1-flash` -> `deepseek-v4.1-flash`,
    `huggingface/BAAI/bge-reranker-base` -> `BAAI/bge-reranker-base`. Ids without a known provider
    prefix (`BAAI/bge-reranker-base`) are returned unchanged."""
    prefix, sep, rest = litellm_model.partition("/")
    if sep and prefix in PROVIDER_PREFIXES and rest:
        return rest
    return litellm_model
