"""Test the SSE dialogue stream end to end, including retrieval.

The generator in sessions.py runs in a request thread, so a scoping mistake
only shows up at runtime.  This exercises the whole path.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))


def main() -> int:
    workdir = Path(tempfile.mkdtemp(prefix="socrata-sse-"))
    os.environ["DATABASE_URL"] = f"sqlite:///{workdir / 'test.db'}"
    os.environ["STORAGE_DIR"] = str(workdir / "storage")
    os.environ["LLM_BASE_URL"] = "http://127.0.0.1:8931/v1"
    os.environ["LLM_API_KEY"] = "stub"
    os.environ["LLM_MODEL"] = "stub-model"
    os.environ["SOCRATIC_MAX_TURNS"] = "3"

    from tests.stub_llm import serve

    httpd = serve(8931)

    from fastapi.testclient import TestClient

    from app.main import app

    failures: list[str] = []

    def check(label: str, condition: bool, detail: str = "") -> None:
        print(f"[{'PASS' if condition else 'FAIL'}] {label}{(' — ' + detail) if detail else ''}")
        if not condition:
            failures.append(label)

    def events(body: str) -> list[tuple[str, dict]]:
        parsed: list[tuple[str, dict]] = []
        for block in body.split("\n\n"):
            if not block.strip():
                continue
            event = "message"
            data = ""
            for line in block.split("\n"):
                if line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:"):
                    data += line[5:].strip()
            if data:
                try:
                    parsed.append((event, json.loads(data)))
                except json.JSONDecodeError:
                    pass
        return parsed

    try:
        with TestClient(app) as client:
            # A project with two chapters, indexed into the vector store.
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as handle:
                handle.write(b"%PDF-1.4\n")
                pdf_path = Path(handle.name)

            with pdf_path.open("rb") as handle:
                response = client.post(
                    "/api/projects",
                    files={"file": ("doc.pdf", handle, "application/pdf")},
                    data={"title": "SSE test"},
                )
            check("upload 201", response.status_code == 201, response.text[:200])
            project_id = response.json()["id"]

            # Give the project chapters directly (parsing is not what we test).
            from sqlmodel import Session as SQLModelSession

            from app.core.db import engine
            from app.models import Chapter, Project

            with SQLModelSession(engine) as db:
                project = db.get(Project, project_id)
                project.status = "ready"
                project.page_count = 2
                db.add(project)
                db.add(
                    Chapter(
                        project_id=project_id,
                        index=0,
                        title="Scaling",
                        start_page=1,
                        end_page=1,
                        text=(
                            "Scaled dot-product attention divides the dot product by "
                            "the square root of the key dimension, which keeps the "
                            "softmax from saturating and the gradients small."
                        ),
                    )
                )
                db.commit()

            # Index it.
            response = client.post(f"/api/projects/{project_id}/reindex")
            check("reindex 200", response.status_code == 200, response.text[:200])
            check(
                "chunks indexed",
                response.json().get("indexed", 0) > 0,
                str(response.json()),
            )

            # A plan, so a reading session can be created.
            response = client.post(
                f"/api/projects/{project_id}/plan", json={"chunk_size": "small"}
            )
            check("plan 200", response.status_code == 200, response.text[:200])

            response = client.post(
                f"/api/sessions/project/{project_id}", json={"plan_session_id": None}
            )
            check("session 201", response.status_code == 201, response.text[:200])
            session_id = response.json()["id"]

            # --- the dialogue stream -----------------------------------
            response = client.post(
                f"/api/sessions/{session_id}/socratic/start", json={"max_turns": 3}
            )
            check("start 200", response.status_code == 200, response.text[:200])
            parsed = events(response.text)
            kinds = [kind for kind, _ in parsed]
            check("meta emitted", "meta" in kinds, str(kinds))
            check("delta emitted", "delta" in kinds, str(kinds))
            check("turn emitted", "turn" in kinds, str(kinds))
            check(
                "no error event",
                "error" not in kinds,
                str([d for k, d in parsed if k == "error"]),
            )

            turn = next((d for k, d in parsed if k == "turn"), None)
            if turn is not None:
                check("turn has text", bool(turn.get("text")), str(turn)[:120])
                check(
                    "turn has retrieved list",
                    isinstance(turn.get("retrieved"), list),
                    str(type(turn.get("retrieved"))),
                )

            # --- a reply, which is where retrieval kicks in -------------
            response = client.post(
                f"/api/sessions/{session_id}/socratic/reply",
                json={"content": "I don't understand why we divide by sqrt(d_k)."},
            )
            check("reply 200", response.status_code == 200, response.text[:200])
            parsed = events(response.text)
            kinds = [kind for kind, _ in parsed]
            check("reply no error", "error" not in kinds, str(kinds))
            check("reply emitted turn", "turn" in kinds, str(kinds))

            turn = next((d for k, d in parsed if k == "turn"), None)
            if turn is not None:
                check(
                    "reply retrieved passages",
                    len(turn.get("retrieved") or []) > 0,
                    str(turn.get("retrieved"))[:200],
                )

            # --- the auto-unload path also runs in the generator --------
            client.put("/api/settings", json={"auto_unload": True, "unload_after_seconds": 0})
            response = client.post(
                f"/api/sessions/{session_id}/socratic/reply",
                json={"content": "Another answer to trigger the cleanup path."},
            )
            check("reply with auto-unload 200", response.status_code == 200)
            parsed = events(response.text)
            check(
                "auto-unload path raised no error",
                "error" not in [k for k, _ in parsed],
                str([d for k, d in parsed if k == "error"]),
            )
    finally:
        httpd.shutdown()

    print()
    if failures:
        print(f"{len(failures)} FAILURES: {failures}")
        return 1
    print("All SSE checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
