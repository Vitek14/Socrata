"""End-to-end API test against a REAL OpenAI-compatible server (Ollama).

Same flow as test_api_flow.py but with a live model, so the actual LLM
prompts, JSON parsing and SSE streaming are exercised.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

TEST_PDF = BACKEND_DIR / "testdata" / "attention.pdf"


def main() -> int:
    workdir = Path(tempfile.mkdtemp(prefix="socrata-real-"))
    os.environ["DATABASE_URL"] = f"sqlite:///{workdir / 'test.db'}"
    os.environ["STORAGE_DIR"] = str(workdir / "storage")
    os.environ["LLM_BASE_URL"] = os.environ.get(
        "TEST_LLM_BASE_URL", "http://127.0.0.1:8080/v1"
    )
    os.environ["LLM_API_KEY"] = os.environ.get("TEST_LLM_API_KEY", "")
    os.environ["LLM_MODEL"] = os.environ.get("TEST_LLM_MODEL", "local-model")
    os.environ["LLM_TIMEOUT"] = "300"
    os.environ["SOCRATIC_MAX_TURNS"] = "3"
    os.environ["SOCRATIC_CONTEXT_CHARS"] = "4000"

    from fastapi.testclient import TestClient

    from app.main import app

    failures: list[str] = []

    def check(label: str, condition: bool, detail: str = "") -> None:
        status = "PASS" if condition else "FAIL"
        print(f"[{status}] {label}{(' — ' + detail) if detail else ''}", flush=True)
        if not condition:
            failures.append(label)

    with TestClient(app) as client:
        with TEST_PDF.open("rb") as handle:
            response = client.post(
                "/api/projects",
                files={"file": ("attention.pdf", handle, "application/pdf")},
                data={"title": "Attention Is All You Need"},
            )
        check("upload 201", response.status_code == 201, response.text[:200])
        project_id = response.json()["id"]

        deadline = time.time() + 900
        detail = None
        while time.time() < deadline:
            detail = client.get(f"/api/projects/{project_id}").json()
            if detail["status"] != "parsing":
                break
            time.sleep(2)
        check(
            "parsed",
            detail is not None and detail["status"] == "ready",
            f"status={detail['status'] if detail else '?'} error={detail.get('error') if detail else ''}",
        )
        if not detail or detail["status"] != "ready":
            return 1
        check("chapters", len(detail["chapters"]) > 0, str(len(detail["chapters"])))
        check("images", len(detail["images"]) > 0, str(len(detail["images"])))
        check("outline", len(detail["outline"]) > 0, str(len(detail["outline"])))

        # --- plan ------------------------------------------------------
        t0 = time.time()
        response = client.post(
            f"/api/projects/{project_id}/plan", json={"chunk_size": "medium", "local": False}
        )
        check("plan 200", response.status_code == 200, response.text[:400])
        if response.status_code != 200:
            return 1
        plan = response.json()
        print(f"    plan took {round(time.time() - t0, 1)}s", flush=True)
        check("plan sessions", len(plan["sessions"]) > 0, str(len(plan["sessions"])))
        if plan["sessions"]:
            print("    session 1:", plan["sessions"][0]["title"], flush=True)
            print("    objectives:", plan["sessions"][0]["objectives"], flush=True)

        # --- session ---------------------------------------------------
        response = client.post(
            f"/api/sessions/project/{project_id}", json={"plan_session_id": None}
        )
        check("session 201", response.status_code == 201, response.text[:300])
        session_id = response.json()["id"]

        # --- dialogue --------------------------------------------------
        t0 = time.time()
        response = client.post(
            f"/api/sessions/{session_id}/socratic/start", json={"max_turns": 3}
        )
        body = response.text
        print(f"    dialogue turn took {round(time.time() - t0, 1)}s", flush=True)
        check("socratic 200", response.status_code == 200, response.text[:200])
        check("sse deltas", "event: delta" in body, body[:200])
        check("sse turn", "event: turn" in body, body[-300:])
        check("no sse error", "event: error" not in body, body[-300:])

        if "event: turn" in body:
            import json

            for block in body.split("\n\n"):
                if block.startswith("event: turn"):
                    payload = json.loads(
                        block.split("data: ", 1)[1].strip().splitlines()[0]
                    )
                    print("    turn payload keys:", sorted(payload.keys()), flush=True)
                    print("    covered:", payload.get("covered"), flush=True)
                    print("    text:", str(payload.get("text"))[:200], flush=True)

        # --- reply -----------------------------------------------------
        response = client.post(
            f"/api/sessions/{session_id}/socratic/reply",
            json={"content": "I don't understand how the scaling factor is derived."},
        )
        check("reply 200", response.status_code == 200)
        check("reply deltas", "event: delta" in response.text, response.text[:200])

        # --- gaps ------------------------------------------------------
        gaps = client.get(f"/api/projects/{project_id}/gaps").json()
        check("gaps listed", len(gaps) > 0, str(len(gaps)))
        if gaps:
            print("    gap:", gaps[0]["text"][:100], flush=True)

        messages = client.get(f"/api/sessions/{session_id}/messages").json()
        check("transcript", len(messages) >= 2, str(len(messages)))
        for message in messages:
            print(f"    [{message['role']}/{message['kind']}] {message['content'][:120]}", flush=True)

    print()
    if failures:
        print(f"{len(failures)} FAILURES: {failures}")
        return 1
    print("Real-LLM flow passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
