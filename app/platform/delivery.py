from __future__ import annotations

from typing import Any

import httpx

from app.config import WEBHOOK_TIMEOUT_SECONDS
from app.db import db_session, new_id, row_to_dict, utcnow
from app.platform.governance import governance_service


class DeliveryService:
    def register_webhook(self, url: str, actor: str) -> dict[str, Any]:
        webhook_id = new_id("wh")
        now = utcnow()
        with db_session() as conn:
            conn.execute(
                "INSERT INTO webhooks (id, url, created_at, created_by, active) VALUES (?, ?, ?, ?, 1)",
                (webhook_id, url, now, actor),
            )
        governance_service.audit(actor, "webhook.register", "webhook", webhook_id, {"url": url})
        return {"id": webhook_id, "url": url, "created_at": now, "created_by": actor, "active": True}

    def list_webhooks(self) -> list[dict[str, Any]]:
        with db_session() as conn:
            rows = conn.execute("SELECT * FROM webhooks ORDER BY created_at DESC").fetchall()
        items = []
        for row in rows:
            item = row_to_dict(row) or {}
            item["active"] = bool(item.get("active"))
            items.append(item)
        return items

    def list_deliveries(self, limit: int = 50) -> list[dict[str, Any]]:
        with db_session() as conn:
            rows = conn.execute(
                "SELECT * FROM webhook_deliveries ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [row_to_dict(row) or {} for row in rows]

    def deliver_job(self, job: dict[str, Any]) -> None:
        payload = {
            "event": "solve.completed",
            "job_id": job["id"],
            "model_id": job["model_id"],
            "version": job["version"],
            "status": job["status"],
            "result": job.get("result"),
        }
        for webhook in self.list_webhooks():
            if not webhook.get("active"):
                continue
            self._post(webhook, job["id"], payload)

    def _post(self, webhook: dict[str, Any], job_id: str, payload: dict[str, Any]) -> None:
        status = "failed"
        code = None
        detail = ""
        try:
            with httpx.Client(timeout=WEBHOOK_TIMEOUT_SECONDS) as client:
                response = client.post(webhook["url"], json=payload)
            code = response.status_code
            status = "delivered" if 200 <= response.status_code < 300 else "failed"
            detail = response.text[:500]
        except Exception as exc:
            detail = str(exc)
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO webhook_deliveries (webhook_id, job_id, status, response_code, detail, at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (webhook["id"], job_id, status, code, detail, utcnow()),
            )


delivery_service = DeliveryService()
