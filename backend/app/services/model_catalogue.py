"""Catalogue of models the user can pick in the settings screen.

Nothing is bundled: every entry carries the link to download the weights
locally, or the id to use with a cloud provider.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ModelEntry:
    id: str
    name: str
    provider: str  # "local" | "openrouter" | "ollama"
    family: str
    parameters: str
    size_hint: str
    context_hint: str
    notes: str = ""
    # Local models: how to get the weights.
    download_url: str = ""
    download_command: str = ""
    # Cloud models: the id to pass as LLM_MODEL.
    cloud_id: str = ""
    tags: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------
# Local models (llama.cpp / GGUF)
# --------------------------------------------------------------------------
LOCAL_MODELS: list[ModelEntry] = [
    ModelEntry(
        id="qwen2.5-7b-instruct-q4",
        name="Qwen2.5 7B Instruct",
        provider="local",
        family="Qwen2.5",
        parameters="7B",
        size_hint="~4.7 GB",
        context_hint="32k (up to 128k with YaRN)",
        notes="Strong all-rounder, good instruction following for its size.",
        download_url="https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF",
        download_command=(
            "huggingface-cli download Qwen/Qwen2.5-7B-Instruct-GGUF "
            "qwen2.5-7b-instruct-q4_k_m.gguf --local-dir ./models"
        ),
        tags=["recommended", "balanced"],
    ),
    ModelEntry(
        id="qwen2.5-3b-instruct-q4",
        name="Qwen2.5 3B Instruct",
        provider="local",
        family="Qwen2.5",
        parameters="3B",
        size_hint="~2.0 GB",
        context_hint="32k",
        notes="Smallest useful option. Fast, but weaker at following the marker protocol.",
        download_url="https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF",
        download_command=(
            "huggingface-cli download Qwen/Qwen2.5-3B-Instruct-GGUF "
            "qwen2.5-3b-instruct-q4_k_m.gguf --local-dir ./models"
        ),
        tags=["light"],
    ),
    ModelEntry(
        id="qwen2.5-14b-instruct-q4",
        name="Qwen2.5 14B Instruct",
        provider="local",
        family="Qwen2.5",
        parameters="14B",
        size_hint="~9 GB",
        context_hint="32k",
        notes="Noticeably better reasoning; needs ~12 GB of VRAM at Q4.",
        download_url="https://huggingface.co/Qwen/Qwen2.5-14B-Instruct-GGUF",
        download_command=(
            "huggingface-cli download Qwen/Qwen2.5-14B-Instruct-GGUF "
            "qwen2.5-14b-instruct-q4_k_m.gguf --local-dir ./models"
        ),
        tags=["quality"],
    ),
    ModelEntry(
        id="llama-3.1-8b-instruct-q4",
        name="Llama 3.1 8B Instruct",
        provider="local",
        family="Llama",
        parameters="8B",
        size_hint="~4.9 GB",
        context_hint="128k",
        notes="Long context and a permissive licence.",
        download_url=(
            "https://huggingface.co/bartowski/"
            "Llama-3.1-8B-Instruct-GGUF"
        ),
        download_command=(
            "huggingface-cli download bartowski/Llama-3.1-8B-Instruct-GGUF "
            "Llama-3.1-8B-Instruct-Q4_K_M.gguf --local-dir ./models"
        ),
        tags=["balanced"],
    ),
    ModelEntry(
        id="mistral-7b-instruct-v0.3-q4",
        name="Mistral 7B Instruct v0.3",
        provider="local",
        family="Mistral",
        parameters="7B",
        size_hint="~4.4 GB",
        context_hint="32k",
        notes="Solid general quality.",
        download_url=(
            "https://huggingface.co/bartowski/"
            "Mistral-7B-Instruct-v0.3-GGUF"
        ),
        download_command=(
            "huggingface-cli download bartowski/Mistral-7B-Instruct-v0.3-GGUF "
            "mistral-7B-instruct-v0.3-Q4_K_M.gguf --local-dir ./models"
        ),
        tags=[],
    ),
    ModelEntry(
        id="gemma-3-4b-instruct-q4",
        name="Gemma 3 4B Instruct",
        provider="local",
        family="Gemma",
        parameters="4B",
        size_hint="~2.5 GB",
        context_hint="32k",
        notes="Good quality per gigabyte.",
        download_url="https://huggingface.co/bartowski/google_gemma-3-4b-it-GGUF",
        download_command=(
            "huggingface-cli download bartowski/google_gemma-3-4b-it-GGUF "
            "google_gemma-3-4b-it-Q4_K_M.gguf --local-dir ./models"
        ),
        tags=["light"],
    ),
    ModelEntry(
        id="nomic-embed-text-v1.5-q4",
        name="Nomic Embed Text v1.5",
        provider="local",
        family="Nomic",
        parameters="137M",
        size_hint="~0.3 GB",
        context_hint="8k",
        notes=(
            "Embedding model for the vector index. Run a second llama-server "
            "with --embedding on it, or let Chroma use its built-in ONNX model."
        ),
        download_url=(
            "https://huggingface.co/nomic-ai/nomic-embed-text-v1.5-GGUF"
        ),
        download_command=(
            "huggingface-cli download nomic-ai/nomic-embed-text-v1.5-GGUF "
            "nomic-embed-text-v1.5.Q4_K_S.gguf --local-dir ./models"
        ),
        tags=["embedding"],
    ),
]


# --------------------------------------------------------------------------
# Ollama (local, but managed as a service)
# --------------------------------------------------------------------------
OLLAMA_MODELS: list[ModelEntry] = [
    ModelEntry(
        id="qwen2.5:7b",
        name="Qwen2.5 7B",
        provider="ollama",
        family="Qwen2.5",
        parameters="7B",
        size_hint="~4.7 GB",
        context_hint="32k",
        notes="Managed by Ollama; Socrata talks to it over its OpenAI-compatible API.",
        download_command="ollama pull qwen2.5:7b",
        download_url="https://ollama.com/library/qwen2.5:7b",
        tags=["recommended"],
    ),
    ModelEntry(
        id="qwen2.5:3b",
        name="Qwen2.5 3B",
        provider="ollama",
        family="Qwen2.5",
        parameters="3B",
        size_hint="~1.9 GB",
        context_hint="32k",
        notes="Fastest local option.",
        download_command="ollama pull qwen2.5:3b",
        download_url="https://ollama.com/library/qwen2.5:3b",
        tags=["light"],
    ),
    ModelEntry(
        id="llama3.1:8b",
        name="Llama 3.1 8B",
        provider="ollama",
        family="Llama",
        parameters="8B",
        size_hint="~4.9 GB",
        context_hint="128k",
        notes="Long context.",
        download_command="ollama pull llama3.1:8b",
        download_url="https://ollama.com/library/llama3.1:8b",
        tags=[],
    ),
]


# --------------------------------------------------------------------------
# Cloud providers
# --------------------------------------------------------------------------
CLOUD_MODELS: list[ModelEntry] = [
    ModelEntry(
        id="openrouter/auto",
        name="OpenRouter Auto",
        provider="openrouter",
        family="router",
        parameters="varies",
        size_hint="n/a",
        context_hint="varies",
        notes="Lets OpenRouter pick a model for the price/quality sweet spot.",
        cloud_id="openrouter/auto",
        download_url="https://openrouter.ai/models",
        tags=["recommended"],
    ),
    ModelEntry(
        id="meta-llama/llama-3.3-70b-instruct",
        name="Llama 3.3 70B Instruct",
        provider="openrouter",
        family="Llama",
        parameters="70B",
        size_hint="n/a",
        context_hint="128k",
        notes="Strong general model; needs a good reason to be this expensive.",
        cloud_id="meta-llama/llama-3.3-70b-instruct",
        download_url="https://openrouter.ai/meta-llama/llama-3.3-70b-instruct",
        tags=["quality"],
    ),
    ModelEntry(
        id="anthropic/claude-sonnet-4.5",
        name="Claude Sonnet 4.5",
        provider="openrouter",
        family="Claude",
        parameters="n/a",
        size_hint="n/a",
        context_hint="200k",
        notes="Excellent at following structured output; the marker protocol is no problem.",
        cloud_id="anthropic/claude-sonnet-4.5",
        download_url="https://openrouter.ai/anthropic/claude-sonnet-4.5",
        tags=["quality"],
    ),
    ModelEntry(
        id="openai/gpt-4o-mini",
        name="GPT-4o mini",
        provider="openrouter",
        family="GPT-4",
        parameters="n/a",
        size_hint="n/a",
        context_hint="128k",
        notes="Cheap and fast, good enough for the dialogue.",
        cloud_id="openai/gpt-4o-mini",
        download_url="https://openrouter.ai/openai/gpt-4o-mini",
        tags=["cheap"],
    ),
    ModelEntry(
        id="google/gemini-2.0-flash-001",
        name="Gemini 2.0 Flash",
        provider="openrouter",
        family="Gemini",
        parameters="n/a",
        size_hint="n/a",
        context_hint="1M",
        notes="Very long context, very fast, inexpensive.",
        cloud_id="google/gemini-2.0-flash-001",
        download_url="https://openrouter.ai/google/gemini-2.0-flash-001",
        tags=["cheap", "long-context"],
    ),
    ModelEntry(
        id="qwen/qwen-2.5-72b-instruct",
        name="Qwen2.5 72B Instruct",
        provider="openrouter",
        family="Qwen2.5",
        parameters="72B",
        size_hint="n/a",
        context_hint="32k",
        notes="Strong open model in the cloud.",
        cloud_id="qwen/qwen-2.5-72b-instruct",
        download_url="https://openrouter.ai/qwen/qwen-2.5-72b-instruct",
        tags=[],
    ),
]


def all_models() -> list[ModelEntry]:
    return LOCAL_MODELS + OLLAMA_MODELS + CLOUD_MODELS


def find_model(model_id: str) -> ModelEntry | None:
    for entry in all_models():
        if entry.id == model_id:
            return entry
    return None


# --------------------------------------------------------------------------
# Provider presets: filling in base_url / api key expectations per provider
# --------------------------------------------------------------------------
PROVIDER_PRESETS: dict[str, dict[str, str]] = {
    "local": {
        "label": "llama.cpp (local server)",
        "base_url": "http://host.docker.internal:8080/v1",
        "api_key_needed": "no",
        "notes": (
            "A llama.cpp server started with `llama-server`. The model id is "
            "only a label — the server serves one model at a time."
        ),
    },
    "ollama": {
        "label": "Ollama (local)",
        "base_url": "http://host.docker.internal:11434/v1",
        "api_key_needed": "no",
        "notes": "Ollama's OpenAI-compatible endpoint.",
    },
    "openrouter": {
        "label": "OpenRouter (cloud)",
        "base_url": "https://openrouter.ai/api/v1",
        "api_key_needed": "yes",
        "notes": "Needs an OpenRouter API key.",
    },
    "custom": {
        "label": "Custom OpenAI-compatible endpoint",
        "base_url": "",
        "api_key_needed": "maybe",
        "notes": "Anything speaking /v1/chat/completions.",
    },
}
