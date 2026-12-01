"""Boot check: the FastAPI app imports, creates tables and serves /api/health."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

workdir = Path(tempfile.mkdtemp(prefix="socrata-boot-"))
os.environ["DATABASE_URL"] = f"sqlite:///{workdir / 'boot.db'}"
os.environ["STORAGE_DIR"] = str(workdir / "storage")
os.environ["LLM_MODEL"] = "stub-model"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def main() -> int:
    failures = []
    with TestClient(app) as client:
        response = client.get("/api/health")
        print("health:", response.status_code, response.text)
        if response.status_code != 200:
            failures.append("health")

        response = client.get("/api/projects")
        print("projects:", response.status_code, response.text)
        if response.status_code != 200:
            failures.append("projects list")

        response = client.get("/openapi.json")
        paths = sorted(response.json().get("paths", {}))
        print("routes:", len(paths))
        for path in paths:
            print("  ", path)

    if failures:
        print("FAILURES:", failures)
        return 1
    print("Boot check passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
