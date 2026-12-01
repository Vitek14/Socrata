"""Reproduce: large non-streaming POST, then a streaming POST, on one client."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openai import OpenAI  # noqa: E402

from tests.stub_llm import serve  # noqa: E402

server = serve(8934)
client = OpenAI(base_url="http://127.0.0.1:8934/v1", api_key="x", timeout=30)

big_system = "You are Socratic. " + ("x" * 12000)
plan_system = "You are the learning planner for Socrata."

print("1) plan-style non-streaming POST")
t0 = time.time()
try:
    r = client.chat.completions.create(
        model="stub", messages=[{"role": "system", "content": plan_system}]
    )
    print("   ok", round(time.time() - t0, 2), "s")
except Exception as exc:
    print("   FAILED", round(time.time() - t0, 2), "s:", type(exc).__name__, exc)

print("2) big-system streaming POST")
t0 = time.time()
try:
    stream = client.chat.completions.create(
        model="stub",
        messages=[{"role": "system", "content": big_system}],
        stream=True,
    )
    text = ""
    for chunk in stream:
        if chunk.choices and chunk.choices[0].delta.content:
            text += chunk.choices[0].delta.content
    print("   ok", round(time.time() - t0, 2), "s:", repr(text[:40]))
except Exception as exc:
    print("   FAILED", round(time.time() - t0, 2), "s:", type(exc).__name__, exc)

print("3) repeat streaming POST")
t0 = time.time()
try:
    stream = client.chat.completions.create(
        model="stub",
        messages=[{"role": "system", "content": big_system}],
        stream=True,
    )
    text = ""
    for chunk in stream:
        if chunk.choices and chunk.choices[0].delta.content:
            text += chunk.choices[0].delta.content
    print("   ok", round(time.time() - t0, 2), "s:", repr(text[:40]))
except Exception as exc:
    print("   FAILED", round(time.time() - t0, 2), "s:", type(exc).__name__, exc)

server.shutdown()
print("done")
