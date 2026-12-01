"""Diagnose the stub server: non-streaming call followed by a streaming call."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openai import OpenAI  # noqa: E402

from tests.stub_llm import serve  # noqa: E402

server = serve(8933)
client = OpenAI(base_url="http://127.0.0.1:8933/v1", api_key="x", timeout=20)

print("1) non-streaming call")
t0 = time.time()
response = client.chat.completions.create(
    model="stub", messages=[{"role": "user", "content": "hello"}]
)
print("   ok in", round(time.time() - t0, 2), "s ->", response.choices[0].message.content[:40])

print("2) streaming call")
t0 = time.time()
stream = client.chat.completions.create(
    model="stub", messages=[{"role": "user", "content": "hello"}], stream=True
)
text = ""
for chunk in stream:
    if chunk.choices and chunk.choices[0].delta.content:
        text += chunk.choices[0].delta.content
print("   ok in", round(time.time() - t0, 2), "s ->", repr(text[:40]))

print("3) second streaming call")
t0 = time.time()
stream = client.chat.completions.create(
    model="stub", messages=[{"role": "user", "content": "hello"}], stream=True
)
text = ""
for chunk in stream:
    if chunk.choices and chunk.choices[0].delta.content:
        text += chunk.choices[0].delta.content
print("   ok in", round(time.time() - t0, 2), "s ->", repr(text[:40]))

server.shutdown()
print("done")
