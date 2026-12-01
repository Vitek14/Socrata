"""A minimal OpenAI-compatible stub server used by the test suite.

It answers chat completion requests with canned, deterministic replies so the
API flow can be exercised without a real model.
"""

from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STATE = {"mode": "plan", "turn": 0}
LOCK = threading.Lock()


PLAN_REPLY = json.dumps(
    {
        "sessions": [
            {
                "title": "Scaffolding the model",
                "chapters": [0, 1],
                "page_start": 1,
                "page_end": 4,
                "estimated_minutes": 20,
                "objectives": [
                    "Explain what attention and self-attention are",
                    "Describe why the architecture replaces recurrence",
                ],
            },
            {
                "title": "Scaled multi-head attention",
                "chapters": [2],
                "page_start": 5,
                "page_end": 6,
                "estimated_minutes": 15,
                "objectives": ["Describe how multi-head attention is computed"],
            },
        ]
    }
)

OBJECTIVES_REPLY = json.dumps(
    [
        "Explain what the encoder-decoder attention mechanism does",
        "Describe the role of positional encodings",
    ]
)


def _plan_reply() -> str:
    return PLAN_REPLY


def _objectives_reply() -> str:
    return OBJECTIVES_REPLY


def _socratic_reply(turn: int) -> str:
    if turn == 0:
        return (
            "[[STATUS:ask]]\n"
            "[[COVERED:]]\n"
            "Before we go further: what problem was the recurrent architecture "
            "struggling with that attention was supposed to solve?"
        )
    if turn == 1:
        return (
            "[[STATUS:ask]]\n"
            "[[COVERED:0]]\n"
            "[[GAPS:[\"how the scaling factor is derived\"]]\n"
            "Good. Now: how would you compute the output of a single attention "
            "head from the query, key and value matrices?"
        )
    return (
        "[[STATUS:close]]\n"
        "[[COVERED:0,1]]\n"
        "That covers the objectives for this chapter. Nice work articulating it "
        "your own way."
    )


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # noqa: D102 - silence access logs
        pass

    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/").endswith("/models"):
            self._send_json(
                {"object": "list", "data": [{"id": "stub-model", "object": "model"}]}
            )
            return
        self._send_json({"error": "not found"}, status=404)

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            request = json.loads(raw)
        except json.JSONDecodeError:
            request = {}

        messages = request.get("messages", [])
        system_prompt = " ".join(
            str(m.get("content", "")) for m in messages if m.get("role") == "system"
        )
        user_prompt = " ".join(
            str(m.get("content", "")) for m in messages if m.get("role") == "user"
        )

        # Order matters: the Socratic prompt is the most specific.
        if "Socratic tutor" in system_prompt:
            with LOCK:
                turn = STATE["turn"]
                STATE["turn"] += 1
            content = _socratic_reply(turn)
        elif "learning planner" in system_prompt:
            content = _plan_reply()
        elif "learning objectives" in system_prompt:
            content = _objectives_reply()
        else:
            content = "ok"

        if request.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            chunks = re.findall(r"\S+\s*", content) or [content]
            for chunk in chunks:
                payload = {
                    "id": "stub",
                    "object": "chat.completion.chunk",
                    "model": request.get("model", "stub-model"),
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"content": chunk},
                            "finish_reason": None,
                        }
                    ],
                }
                self.wfile.write(f"data: {json.dumps(payload)}\n\n".encode())
                self.wfile.flush()
            done = {
                "id": "stub",
                "object": "chat.completion.chunk",
                "model": request.get("model", "stub-model"),
                "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            }
            self.wfile.write(f"data: {json.dumps(done)}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
            self.close_connection = True
            return

        self._send_json(
            {
                "id": "stub",
                "object": "chat.completion",
                "model": request.get("model", "stub-model"),
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": content},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            }
        )


def serve(port: int = 8931) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


if __name__ == "__main__":
    import time

    httpd = serve()
    print("stub llm on http://127.0.0.1:8931/v1")
    while True:
        time.sleep(1)
