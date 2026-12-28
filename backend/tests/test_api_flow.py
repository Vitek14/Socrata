"""End-to-end API test using the stub LLM server.

Covers: upload -> background parse -> plan -> reading session -> Socratic
dialogue (SSE) -> knowledge gaps.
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
    workdir = Path(tempfile.mkdtemp(prefix="socrata-test-"))
    os.environ["DATABASE_URL"] = f"sqlite:///{workdir / 'test.db'}"
    os.environ["STORAGE_DIR"] = str(workdir / "storage")
    os.environ["LLM_BASE_URL"] = "http://127.0.0.1:8931/v1"
    os.environ["LLM_API_KEY"] = "stub"
    os.environ["LLM_MODEL"] = "stub-model"
    os.environ["SOCRATIC_MAX_TURNS"] = "4"

    from tests.stub_llm import serve

    httpd = serve(8931)

    from fastapi.testclient import TestClient

    from app.main import app

    failures: list[str] = []

    def check(label: str, condition: bool, detail: str = "") -> None:
        status = "PASS" if condition else "FAIL"
        print(f"[{status}] {label}{(' — ' + detail) if detail else ''}")
        if not condition:
            failures.append(label)

    try:
        with TestClient(app) as client:
            response = client.get("/api/health")
            check("health endpoint", response.status_code == 200, response.text[:120])

            # --- upload -------------------------------------------------
            with TEST_PDF.open("rb") as handle:
                response = client.post(
                    "/api/projects",
                    files={"file": ("attention.pdf", handle, "application/pdf")},
                    data={"title": "Attention Is All You Need"},
                )
            check("upload returns 201", response.status_code == 201, response.text[:200])
            project = response.json()
            project_id = project["id"]
            check("project starts as parsing", project["status"] == "parsing", project["status"])

            # --- background parse ---------------------------------------
            deadline = time.time() + 900
            detail = None
            while time.time() < deadline:
                detail = client.get(f"/api/projects/{project_id}").json()
                if detail["status"] != "parsing":
                    break
                time.sleep(2)
            check(
                "parsing finished",
                detail is not None and detail["status"] == "ready",
                f"status={detail['status'] if detail else '?'} error={detail.get('error') if detail else ''}",
            )
            if detail is None or detail["status"] != "ready":
                return 1

            check("pages extracted", detail["page_count"] > 0, str(detail["page_count"]))
            check("chapters extracted", len(detail["chapters"]) > 0, str(len(detail["chapters"])))
            check("chapter text non-empty", len(detail["chapters"][0]["text"]) > 200)
            check("outline extracted", len(detail["outline"]) > 0, str(len(detail["outline"])))

            # --- plan ---------------------------------------------------
            response = client.post(
                f"/api/projects/{project_id}/plan", json={"chunk_size": "medium", "local": False}
            )
            check("plan endpoint 200", response.status_code == 200, response.text[:300])
            plan = response.json()
            check("plan has sessions", len(plan["sessions"]) > 0, str(len(plan["sessions"])))
            check(
                "plan sessions have objectives",
                all(len(s["objectives"]) > 0 for s in plan["sessions"]),
            )

            # --- reading session ---------------------------------------
            response = client.post(
                f"/api/sessions/project/{project_id}", json={"plan_session_id": None}
            )
            check("session created", response.status_code == 201, response.text[:300])
            session = response.json()
            session_id = session["id"]
            check("session has chapter", session["chapter"] is not None)
            check("session chapter has text", len(session["chapter"]["text"]) > 200)

            # --- socratic dialogue -------------------------------------
            response = client.post(
                f"/api/sessions/{session_id}/socratic/start", json={"max_turns": None}
            )
            check("socratic start 200", response.status_code == 200, response.text[:200])
            body = response.text
            check("sse emitted deltas", "event: delta" in body)
            check("sse emitted turn", "event: turn" in body)

            response = client.post(
                f"/api/sessions/{session_id}/socratic/reply",
                json={"content": "I don't understand how the scaling factor is derived."},
            )
            check("socratic reply 200", response.status_code == 200, response.text[:200])
            check("reply stream emits turn", "event: turn" in response.text)

            # --- gaps ---------------------------------------------------
            response = client.get(f"/api/projects/{project_id}/gaps")
            check("gaps endpoint 200", response.status_code == 200)
            gaps = response.json()
            check("gap detected from answer", len(gaps) > 0, f"{len(gaps)} gaps")
            if gaps:
                print("    detected gap:", gaps[0]["text"][:90])

            response = client.post(
                f"/api/projects/{project_id}/gaps",
                json={"text": "Manual gap", "detail": "added by test"},
            )
            check("manual gap created", response.status_code == 201, response.text[:200])

            response = client.patch(
                f"/api/projects/{project_id}/gaps/{gaps[0]['id']}", json={"resolved": True}
            )
            check("gap resolve 200", response.status_code == 200, response.text[:200])

            # --- messages -----------------------------------------------
            response = client.get(f"/api/sessions/{session_id}/messages")
            check("messages endpoint 200", response.status_code == 200)
            messages = response.json()
            check("transcript recorded", len(messages) >= 2, str(len(messages)))

            # --- error handling -----------------------------------------
            response = client.get("/api/projects/999999")
            check("missing project -> 404", response.status_code == 404, response.text[:120])

            response = client.post(
                "/api/projects",
                files={"file": ("notes.txt", b"hello", "text/plain")},
            )
            check("non-pdf -> 415", response.status_code == 415, response.text[:120])

            response = client.post(
                f"/api/projects/{project_id}/plan", json={"chunk_size": "huge"}
            )
            check("invalid chunk size -> 422", response.status_code == 422, response.text[:120])
    finally:
        httpd.shutdown()

    print()
    if failures:
        print(f"{len(failures)} FAILURES: {failures}")
        return 1
    print("All API flow checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
