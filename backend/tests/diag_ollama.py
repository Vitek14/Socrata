"""Raw chunk-level diagnosis of Ollama's OpenAI-compatible streaming."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402

BASE = "http://127.0.0.1:11434/v1"

CONTEXT = ("attention is a mechanism that lets a model weigh the importance of "
           "different parts of the input. ") * 90

PAYLOAD = {
    "model": "qwen2.5:3b",
    "messages": [
        {
            "role": "system",
            "content": (
                "You are Socratic, a Socratic tutor. Ask ONE probing question at a "
                "time. Never lecture.\n\n"
                f"Chapter content:\n---\n{CONTEXT}\n---\n"
                "Start with the first probing question now."
            ),
        }
    ],
    "stream": True,
    "max_tokens": 200,
}


def run(label: str, payload: dict) -> None:
    print(f"\n=== {label} ===")
    t0 = time.time()
    chunks = 0
    text = ""
    with httpx.stream("POST", f"{BASE}/chat/completions", json=payload, timeout=300) as response:
        print("status:", response.status_code, "headers:", dict(response.headers).get("content-type"))
        for line in response.iter_lines():
            if not line.startswith("data: "):
                continue
            body = line[6:]
            if body.strip() == "[DONE]":
                print("  [DONE] at", round(time.time() - t0, 1), "s")
                break
            chunks += 1
            import json

            data = json.loads(body)
            delta = data["choices"][0].get("delta", {})
            content = delta.get("content")
            if content:
                text += content
            if chunks <= 3 or chunks % 25 == 0:
                print(f"  chunk {chunks}: {delta!r} finish={data['choices'][0].get('finish_reason')!r}")
    print(f"  elapsed={round(time.time() - t0, 1)}s chunks={chunks} textlen={len(text)}")
    print("  TEXT:", repr(text[:300]))


def run_nonstream() -> None:
    print("\n=== non-streaming, same prompt ===")
    payload = dict(PAYLOAD)
    payload["stream"] = False
    t0 = time.time()
    response = httpx.post(f"{BASE}/chat/completions", json=payload, timeout=300)
    print("status:", response.status_code, "elapsed:", round(time.time() - t0, 1), "s")
    body = response.json()
    print("  content:", repr(body["choices"][0]["message"]["content"][:300]))
    print("  finish:", body["choices"][0].get("finish_reason"))
    print("  usage:", body.get("usage"))


run_nonstream()
run("streaming", PAYLOAD)
