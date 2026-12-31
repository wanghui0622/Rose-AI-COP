from __future__ import annotations

from typing import Any

from app.db import db_session, dumps, loads, new_id, row_to_dict, utcnow
from app.ir.validate import validate_ir


class GovernanceError(ValueError):
    pass


class GovernanceService:
    def audit(self, actor: str, action: str, entity_type: str, entity_id: str, detail: dict[str, Any]) -> None:
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO audit_logs (at, actor, action, entity_type, entity_id, detail)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (utcnow(), actor, action, entity_type, entity_id, dumps(detail)),
            )

    def list_audit(self, limit: int = 100) -> list[dict[str, Any]]:
        with db_session() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        items = []
        for row in rows:
            item = row_to_dict(row) or {}
            item["detail"] = loads(item.get("detail"), {})
            items.append(item)
        return items

    def create_model(
        self,
        *,
        ir: dict[str, Any],
        actor: str,
        source: str,
        notes: list[str] | None = None,
        name: str | None = None,
    ) -> dict[str, Any]:
        validation = validate_ir(ir)
        model_id = new_id("mdl")
        version_id = new_id("ver")
        now = utcnow()
        model_name = name or ir.get("name") or "未命名模型"
        with db_session() as conn:
            conn.execute(
                "INSERT INTO models (id, name, created_at, created_by) VALUES (?, ?, ?, ?)",
                (model_id, model_name, now, actor),
            )
            conn.execute(
                """
                INSERT INTO model_versions (
                    id, model_id, version, ir_json, source, validation_status, validation_errors,
                    review_status, created_at, created_by, notes_json
                ) VALUES (?, ?, 1, ?, ?, ?, ?, 'pending_review', ?, ?, ?)
                """,
                (
                    version_id,
                    model_id,
                    dumps(ir),
                    source,
                    "valid" if validation.ok else "invalid",
                    dumps(validation.as_dict()),
                    now,
                    actor,
                    dumps(notes or []),
                ),
            )
        self.audit(
            actor,
            "model.create",
            "model",
            model_id,
            {"version": 1, "source": source, "validation_ok": validation.ok, "name": model_name},
        )
        return self.get_model(model_id)

    def add_version(
        self,
        model_id: str,
        *,
        ir: dict[str, Any],
        actor: str,
        source: str,
        notes: list[str] | None = None,
    ) -> dict[str, Any]:
        current = self.get_model(model_id)
        if current is None:
            raise GovernanceError("模型不存在")
        validation = validate_ir(ir)
        next_version = int(current["latest_version"]) + 1
        version_id = new_id("ver")
        now = utcnow()
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO model_versions (
                    id, model_id, version, ir_json, source, validation_status, validation_errors,
                    review_status, created_at, created_by, notes_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending_review', ?, ?, ?)
                """,
                (
                    version_id,
                    model_id,
                    next_version,
                    dumps(ir),
                    source,
                    "valid" if validation.ok else "invalid",
                    dumps(validation.as_dict()),
                    now,
                    actor,
                    dumps(notes or []),
                ),
            )
            if ir.get("name"):
                conn.execute("UPDATE models SET name = ? WHERE id = ?", (ir["name"], model_id))
        self.audit(
            actor,
            "model.version.create",
            "model",
            model_id,
            {"version": next_version, "source": source, "validation_ok": validation.ok},
        )
        return self.get_version(model_id, next_version)

    def list_models(self) -> list[dict[str, Any]]:
        with db_session() as conn:
            rows = conn.execute("SELECT * FROM models ORDER BY created_at DESC").fetchall()
        return [self.get_model(row["id"]) for row in rows if self.get_model(row["id"])]

    def get_model(self, model_id: str) -> dict[str, Any] | None:
        with db_session() as conn:
            model = row_to_dict(conn.execute("SELECT * FROM models WHERE id = ?", (model_id,)).fetchone())
            if model is None:
                return None
            versions = conn.execute(
                "SELECT version, validation_status, review_status, source, created_at, created_by FROM model_versions WHERE model_id = ? ORDER BY version DESC",
                (model_id,),
            ).fetchall()
        latest = versions[0]["version"] if versions else 0
        model["latest_version"] = latest
        model["versions"] = [row_to_dict(row) for row in versions]
        if latest:
            model["latest"] = self.get_version(model_id, latest)
        return model

    def get_version(self, model_id: str, version: int) -> dict[str, Any] | None:
        with db_session() as conn:
            row = conn.execute(
                "SELECT * FROM model_versions WHERE model_id = ? AND version = ?",
                (model_id, version),
            ).fetchone()
        item = row_to_dict(row)
        if item is None:
            return None
        item["ir"] = loads(item.pop("ir_json"), {})
        item["validation"] = loads(item.pop("validation_errors"), {})
        item["notes"] = loads(item.pop("notes_json"), [])
        return item

    def validate_version(self, model_id: str, version: int, actor: str) -> dict[str, Any]:
        item = self.get_version(model_id, version)
        if item is None:
            raise GovernanceError("模型版本不存在")
        validation = validate_ir(item["ir"])
        with db_session() as conn:
            conn.execute(
                """
                UPDATE model_versions
                SET validation_status = ?, validation_errors = ?
                WHERE model_id = ? AND version = ?
                """,
                (
                    "valid" if validation.ok else "invalid",
                    dumps(validation.as_dict()),
                    model_id,
                    version,
                ),
            )
        self.audit(
            actor,
            "model.validate",
            "model",
            model_id,
            {"version": version, "ok": validation.ok, "issue_count": len(validation.issues)},
        )
        refreshed = self.get_version(model_id, version)
        assert refreshed is not None
        return refreshed

    def review_version(
        self,
        model_id: str,
        version: int,
        *,
        actor: str,
        decision: str,
        comment: str = "",
    ) -> dict[str, Any]:
        if decision not in {"approved", "rejected"}:
            raise GovernanceError("审阅结论只能是 approved 或 rejected")
        item = self.get_version(model_id, version)
        if item is None:
            raise GovernanceError("模型版本不存在")
        if decision == "approved" and item["validation_status"] != "valid":
            raise GovernanceError("模型未通过校验，不能批准求解")
        now = utcnow()
        with db_session() as conn:
            conn.execute(
                """
                UPDATE model_versions
                SET review_status = ?, review_comment = ?, reviewed_by = ?, reviewed_at = ?
                WHERE model_id = ? AND version = ?
                """,
                (decision, comment, actor, now, model_id, version),
            )
        self.audit(
            actor,
            "model.review",
            "model",
            model_id,
            {"version": version, "decision": decision, "comment": comment},
        )
        refreshed = self.get_version(model_id, version)
        assert refreshed is not None
        return refreshed


governance_service = GovernanceService()
