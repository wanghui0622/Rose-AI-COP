import time

from fastapi.testclient import TestClient

from app.main import app
from app.platform.scheduler import scheduler_service


def _wait_job(client: TestClient, job_id: str, timeout: float = 12.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] not in {"queued", "running"}:
            return job
        time.sleep(0.2)
    raise AssertionError(f"job {job_id} did not finish")


def test_review_gate_and_demo_solve(isolated_db):
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        created = client.post("/api/models/from-demo", json={"demo_id": "task_assignment", "actor": "测试员"})
        assert created.status_code == 200
        model = created.json()["model"]
        version = model["latest"]["version"]
        blocked = client.post(
            f"/api/models/{model['id']}/versions/{version}/solve",
            json={"actor": "测试员", "time_limit_seconds": 5},
        )
        assert blocked.status_code == 400

        reviewed = client.post(
            f"/api/models/{model['id']}/versions/{version}/review",
            json={"decision": "approved", "actor": "测试员", "comment": "可以求解"},
        )
        assert reviewed.status_code == 200
        job = client.post(
            f"/api/models/{model['id']}/versions/{version}/solve",
            json={"actor": "测试员", "time_limit_seconds": 5},
        ).json()
        finished = _wait_job(client, job["id"])
        assert finished["status"] == "succeeded"
        assert finished["result"]["status"] in {"OPTIMAL", "FEASIBLE"}
        assert finished["result"]["assignments"]

        audit = client.get("/api/audit").json()["items"]
        actions = {item["action"] for item in audit}
        assert "model.create" in actions
        assert "model.review" in actions
        assert "job.enqueue" in actions


def test_from_text_fallback_creates_reviewable_model(isolated_db):
    with TestClient(app) as client:
        created = client.post(
            "/api/models/from-text",
            json={"text": "请为 6 名护士安排 7 天排班", "actor": "测试员"},
        )
        assert created.status_code == 200
        latest = created.json()["model"]["latest"]
        assert latest["review_status"] == "pending_review"
        assert latest["validation_status"] == "valid"
        assert latest["ir"]["metadata"]["scenario"] == "nurse_rostering"


def test_manual_invalid_ir_cannot_be_approved(isolated_db):
    with TestClient(app) as client:
        created = client.post(
            "/api/models",
            json={
                "actor": "测试员",
                "ir": {
                    "name": "坏模型",
                    "variables": [{"name": "x", "kind": "bool"}],
                    "constraints": [
                        {"id": "c1", "kind": "equality", "left": "missing", "right_const": 1}
                    ],
                },
            },
        )
        model = created.json()["model"]
        assert model["latest"]["validation_status"] == "invalid"
        reviewed = client.post(
            f"/api/models/{model['id']}/versions/1/review",
            json={"decision": "approved", "actor": "测试员"},
        )
        assert reviewed.status_code == 400
