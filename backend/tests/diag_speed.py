"""Measure Ollama prefill and generation throughput."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402

BASE = "http://127.0.0.1:11434/v1"

FILLER = "The transformer uses attention to weigh the importance of tokens. " * 200


def measure(label: str, prompt: str, max_tokens: int) -> None:
    payload = {
        "model": "qwen2.5:3b",
        "messages": [{"role": "user", "content": prompt}],
        "stream": True,
        "max_tokens": max_tokens,
    }
    t0 = time.time()
    first_token_at = None
    tokens = 0
    text = ""
    with httpx.stream("POST", f"{BASE}/chat/completions", json=payload, timeout=600) as response:
        for line in response.iter_lines():
            if not line.startswith("data: "):
                continue
            body = line[6:].strip()
            if body == "[DONE]":
                break
            import json

            content = json.loads(body)["choices"][0].get("delta", {}).get("content")
            if content:
                if first_token_at is None:
                    first_token_at = time.time()
                tokens += 1
                text += content
    total = time.time() - t0
    prefill = (first_token_at - t0) if first_token_at else total
    gen = total - prefill
    rate = tokens / gen if gen > 0 else 0
    print(
        f"{label}: total={total:.1f}s prefill={prefill:.1f}s "
        f"gen={gen:.1f}s chunks={tokens} rate={rate:.1f} tok/s"
    )
    print(f"   text: {text[:120]!r}")


measure("short prompt", "Reply with the single word OK.", 20)
measure("4k filler prompt", FILLER + "\n\nReply with the single word OK.", 20)
measure("long JSON generation", "Output a JSON array of 30 objects with 'title' and 'minutes' keys about studying topics.", 1200)
