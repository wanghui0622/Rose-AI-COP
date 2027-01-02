from __future__ import annotations

import threading
import time
from typing import Any

from app.config import DEFAULT_SOLVE_TIME_LIMIT, SCHEDULER_POLL_SECONDS
from app.db import db_session, dumps, loads, new_id, row_to_dict, utcnow
from app.platform.delivery import delivery_service
from app.platform.governance import GovernanceError, governance_service
from app.solver.engine import solve_ir


class SchedulerError(ValueError):
    pass


class SchedulerService:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="rose-solve-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def enqueue(
        self,
        *,
        model_id: str,
        version: int,
        actor: str,
        time_limit_seconds: float | None = None,
    ) -> dict[str, Any]:
        item = governance_service.get_version(model_id, version)
        if item is None:
            raise SchedulerError("模型版本不存在")
        if item["validation_status"] != "valid":
            raise SchedulerError("模型未通过校验，不能求解")
        if item["review_status"] != "approved":
            raise SchedulerError("模型尚未通过人工审阅，不能求解")

        job_id = new_id("job")
        now = utcnow()
        limit = float(time_limit_seconds or DEFAULT_SOLVE_TIME_LIMIT)
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO solve_jobs (
                    id, model_id, version, status, time_limit_seconds, created_at, created_by
                ) VALUES (?, ?, ?, 'queued', ?, ?, ?)
                """,
                (job_id, model_id, version, limit, now, actor),
            )
        governance_service.audit(
            actor,
            "job.enqueue",
            "job",
            job_id,
            {"model_id": model_id, "version": version, "time_limit_seconds": limit},
        )
        job = self.get_job(job_id)
        assert job is not None
        return job

    def list_jobs(self, limit: int = 50) -> list[dict[str, Any]]:
        with db_session() as conn:
            rows = conn.execute(
                "SELECT * FROM solve_jobs ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._hydrate(row_to_dict(row) or {}) for row in rows]

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with db_session() as conn:
            row = conn.execute("SELECT * FROM solve_jobs WHERE id = ?", (job_id,)).fetchone()
        item = row_to_dict(row)
        if item is None:
            return None
        return self._hydrate(item)

    def _hydrate(self, item: dict[str, Any]) -> dict[str, Any]:
        item["result"] = loads(item.pop("result_json", None), None)
        return item

    def _loop(self) -> None:
        while not self._stop.is_set():
            job = self._claim_next()
            if job is None:
                time.sleep(SCHEDULER_POLL_SECONDS)
                continue
            self._run_job(job)

    def _claim_next(self) -> dict[str, Any] | None:
        with db_session() as conn:
            row = conn.execute(
                "SELECT * FROM solve_jobs WHERE status = 'queued' ORDER BY created_at ASC LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            now = utcnow()
            conn.execute(
                "UPDATE solve_jobs SET status = 'running', started_at = ? WHERE id = ? AND status = 'queued'",
                (now, row["id"]),
            )
            claimed = conn.execute("SELECT * FROM solve_jobs WHERE id = ?", (row["id"],)).fetchone()
        item = row_to_dict(claimed)
        return item

    def _run_job(self, job: dict[str, Any]) -> None:
        job_id = job["id"]
        try:
            version = governance_service.get_version(job["model_id"], int(job["version"]))
            if version is None:
                raise RuntimeError("求解时找不到模型版本")
            result = solve_ir(version["ir"], time_limit_seconds=float(job["time_limit_seconds"]))
            status = {
                "OPTIMAL": "succeeded",
                "FEASIBLE": "succeeded",
                "INFEASIBLE": "infeasible",
                "MODEL_INVALID": "failed",
                "UNKNOWN": "failed",
            }.get(result.status, "failed")
            with db_session() as conn:
                conn.execute(
                    """
                    UPDATE solve_jobs
                    SET status = ?, finished_at = ?, result_json = ?, error = ?
                    WHERE id = ?
                    """,
                    (
                        status,
                        utcnow(),
                        dumps(result.as_dict()),
                        None if status != "failed" else result.message,
                        job_id,
                    ),
                )
            governance_service.audit(
                "scheduler",
                "job.complete",
                "job",
                job_id,
                {"status": status, "solver_status": result.status, "objective": result.objective},
            )
        except Exception as exc:
            with db_session() as conn:
                conn.execute(
                    """
                    UPDATE solve_jobs
                    SET status = 'failed', finished_at = ?, error = ?
                    WHERE id = ?
                    """,
                    (utcnow(), str(exc), job_id),
                )
            governance_service.audit("scheduler", "job.fail", "job", job_id, {"error": str(exc)})

        finished = self.get_job(job_id)
        if finished:
            delivery_service.deliver_job(finished)


scheduler_service = SchedulerService()
