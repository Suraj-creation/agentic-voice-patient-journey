import base64
import threading
from collections.abc import Iterator, Sequence
from typing import Any
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.agent.intent import AgentIntent
from app.agent.models import AgentCheckpoint, AgentExecutionState
from app.core.exceptions import ForbiddenError, NotFoundError
from app.modules.auth.models import User, UserRole

_PERSISTED_ENTITY_KEYS = (
    "_remaining_reads",
    "_read_doctor",
    "_read_service",
    "_booking_open",
    "_booking_flexible",
    "doctor_name",
    "department_or_specialisation",
    "preferred_date",
    "preferred_time",
    "_doctor_id",
    "_doctor_name",
    "_department_id",
    "time_window",
    "_offered_doctors",
    "_offered_slots",
    "_flow",
    "_announced_msgs",
)


class SQLAlchemyCheckpointSaver(BaseCheckpointSaver[str]):
    """LangGraph BaseCheckpointSaver backed by SQLAlchemy (PostgreSQL 17 & SQLite)."""

    def __init__(self, db: Session, *, defer_db_flush: bool = False) -> None:
        super().__init__()
        self.db = db
        self.defer_db_flush = defer_db_flush
        self._lock = threading.Lock()
        # Thread-safe in-turn staging prevents LangGraph background checkpoint threads
        # from mutating the caller thread's SQLAlchemy Session concurrently.
        self._staged: dict[tuple[str, str, str], dict[str, Any]] = {}

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        cfg = config.get("configurable", {})
        thread_id = str(cfg.get("thread_id", ""))
        checkpoint_ns = str(cfg.get("checkpoint_ns", ""))
        checkpoint_id = cfg.get("checkpoint_id")
        if not thread_id:
            return None

        with self._lock:
            staged_matches = [
                item
                for (tid, ns, _cid), item in self._staged.items()
                if tid == thread_id and ns == checkpoint_ns
            ]
            if checkpoint_id:
                item = self._staged.get((thread_id, checkpoint_ns, str(checkpoint_id)))
                if item is not None:
                    return self._staged_to_tuple(item)
            elif staged_matches:
                latest_staged = max(staged_matches, key=lambda x: x["checkpoint_id"])
                return self._staged_to_tuple(latest_staged)

        stmt = select(AgentCheckpoint).where(
            AgentCheckpoint.thread_id == thread_id,
            AgentCheckpoint.checkpoint_ns == checkpoint_ns,
        )
        if checkpoint_id:
            stmt = stmt.where(AgentCheckpoint.checkpoint_id == str(checkpoint_id))
        else:
            stmt = stmt.order_by(AgentCheckpoint.checkpoint_id.desc())

        row = self.db.scalar(stmt)
        if row is None:
            return None

        return self._row_to_tuple(row)

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        stmt = select(AgentCheckpoint)
        if config is not None:
            cfg = config.get("configurable", {})
            if cfg.get("thread_id"):
                stmt = stmt.where(AgentCheckpoint.thread_id == str(cfg["thread_id"]))
            if "checkpoint_ns" in cfg:
                stmt = stmt.where(AgentCheckpoint.checkpoint_ns == str(cfg["checkpoint_ns"]))
        if before is not None:
            before_id = before.get("configurable", {}).get("checkpoint_id")
            if before_id:
                stmt = stmt.where(AgentCheckpoint.checkpoint_id < str(before_id))

        stmt = stmt.order_by(AgentCheckpoint.checkpoint_id.desc())
        if limit is not None:
            stmt = stmt.limit(limit)

        rows = list(self.db.scalars(stmt).all())
        for row in rows:
            if filter:
                meta = row.metadata_json or {}
                if any(meta.get(k) != v for k, v in filter.items()):
                    continue
            yield self._row_to_tuple(row)

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        cfg = config.get("configurable", {})
        thread_id = str(cfg["thread_id"])
        checkpoint_ns = str(cfg.get("checkpoint_ns", ""))
        parent_id = cfg.get("checkpoint_id")
        checkpoint_id = str(checkpoint["id"])

        ck_type, ck_bytes = self.serde.dumps_typed(checkpoint)
        ck_blob = base64.b64encode(ck_bytes).decode("ascii")
        meta_dict = {
            k: v
            for k, v in dict(metadata).items()
            if isinstance(v, str | int | float | bool | type(None))
        }
        entry = {
            "thread_id": thread_id,
            "checkpoint_ns": checkpoint_ns,
            "checkpoint_id": checkpoint_id,
            "parent_checkpoint_id": str(parent_id) if parent_id else None,
            "checkpoint_type": ck_type,
            "checkpoint_blob": ck_blob,
            "metadata_json": meta_dict,
            "pending_writes_json": [],
        }

        if self.defer_db_flush:
            with self._lock:
                self._staged[(thread_id, checkpoint_ns, checkpoint_id)] = entry
        else:
            self._upsert_entry_to_db(entry)
            self.db.flush()

        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint_id,
            }
        }

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        cfg = config.get("configurable", {})
        thread_id = str(cfg.get("thread_id", ""))
        checkpoint_ns = str(cfg.get("checkpoint_ns", ""))
        checkpoint_id = str(cfg.get("checkpoint_id", ""))
        if not thread_id or not checkpoint_id:
            return

        serialized_writes = []
        for channel, value in writes:
            val_type, val_bytes = self.serde.dumps_typed(value)
            serialized_writes.append(
                {
                    "task_id": task_id,
                    "task_path": task_path,
                    "channel": channel,
                    "val_type": val_type,
                    "val_blob": base64.b64encode(val_bytes).decode("ascii"),
                }
            )

        if self.defer_db_flush:
            with self._lock:
                key = (thread_id, checkpoint_ns, checkpoint_id)
                if key in self._staged:
                    self._staged[key]["pending_writes_json"].extend(serialized_writes)
            return

        row = self.db.scalar(
            select(AgentCheckpoint).where(
                AgentCheckpoint.thread_id == thread_id,
                AgentCheckpoint.checkpoint_ns == checkpoint_ns,
                AgentCheckpoint.checkpoint_id == checkpoint_id,
            )
        )
        if row is None:
            return

        updated = list(row.pending_writes_json or [])
        updated.extend(serialized_writes)
        row.pending_writes_json = updated
        self.db.flush()

    def flush_to_db(self) -> None:
        """Persist all buffered LangGraph checkpoints onto self.db on the caller thread."""
        with self._lock:
            entries = list(self._staged.values())
            self._staged.clear()
        if not entries:
            return
        for entry in entries:
            self._upsert_entry_to_db(entry)
        self.db.flush()

    def _upsert_entry_to_db(self, entry: dict[str, Any]) -> None:
        existing = self.db.scalar(
            select(AgentCheckpoint).where(
                AgentCheckpoint.thread_id == entry["thread_id"],
                AgentCheckpoint.checkpoint_ns == entry["checkpoint_ns"],
                AgentCheckpoint.checkpoint_id == entry["checkpoint_id"],
            )
        )
        if existing is None:
            self.db.add(AgentCheckpoint(**entry))
        else:
            existing.checkpoint_type = entry["checkpoint_type"]
            existing.checkpoint_blob = entry["checkpoint_blob"]
            existing.metadata_json = entry["metadata_json"]
            existing.pending_writes_json = list(entry["pending_writes_json"])

    def delete_thread(self, thread_id: str) -> None:
        with self._lock:
            keys = [k for k in self._staged if k[0] == str(thread_id)]
            for k in keys:
                self._staged.pop(k, None)
        self.db.execute(delete(AgentCheckpoint).where(AgentCheckpoint.thread_id == str(thread_id)))
        self.db.flush()

    def _staged_to_tuple(self, entry: dict[str, Any]) -> CheckpointTuple:
        checkpoint = self.serde.loads_typed(
            (entry["checkpoint_type"], base64.b64decode(entry["checkpoint_blob"].encode("ascii")))
        )
        pending_writes = [
            (
                item["task_id"],
                item["channel"],
                self.serde.loads_typed(
                    (item["val_type"], base64.b64decode(item["val_blob"].encode("ascii")))
                ),
            )
            for item in (entry["pending_writes_json"] or [])
        ]
        parent_config: RunnableConfig | None = (
            {
                "configurable": {
                    "thread_id": entry["thread_id"],
                    "checkpoint_ns": entry["checkpoint_ns"],
                    "checkpoint_id": entry["parent_checkpoint_id"],
                }
            }
            if entry["parent_checkpoint_id"]
            else None
        )
        return CheckpointTuple(
            config={
                "configurable": {
                    "thread_id": entry["thread_id"],
                    "checkpoint_ns": entry["checkpoint_ns"],
                    "checkpoint_id": entry["checkpoint_id"],
                }
            },
            checkpoint=checkpoint,
            metadata=dict(entry["metadata_json"] or {}),  # type: ignore[arg-type]
            parent_config=parent_config,
            pending_writes=pending_writes,
        )

    def _row_to_tuple(self, row: AgentCheckpoint) -> CheckpointTuple:
        checkpoint = self.serde.loads_typed(
            (row.checkpoint_type, base64.b64decode(row.checkpoint_blob.encode("ascii")))
        )
        pending_writes = [
            (
                item["task_id"],
                item["channel"],
                self.serde.loads_typed(
                    (item["val_type"], base64.b64decode(item["val_blob"].encode("ascii")))
                ),
            )
            for item in (row.pending_writes_json or [])
        ]
        parent_config: RunnableConfig | None = (
            {
                "configurable": {
                    "thread_id": row.thread_id,
                    "checkpoint_ns": row.checkpoint_ns,
                    "checkpoint_id": row.parent_checkpoint_id,
                }
            }
            if row.parent_checkpoint_id
            else None
        )
        return CheckpointTuple(
            config={
                "configurable": {
                    "thread_id": row.thread_id,
                    "checkpoint_ns": row.checkpoint_ns,
                    "checkpoint_id": row.checkpoint_id,
                }
            },
            checkpoint=checkpoint,
            metadata=dict(row.metadata_json or {}),  # type: ignore[arg-type]
            parent_config=parent_config,
            pending_writes=pending_writes,
        )


class AgentMemoryStore:
    """Manages persistent AgentExecutionState separately from chat history and journeys."""

    @staticmethod
    def get_for_actor(
        db: Session, *, conversation_id: UUID, actor: User
    ) -> AgentExecutionState | None:
        if actor.role != UserRole.PATIENT:
            raise ForbiddenError("Only authenticated patients can access patient agent state.")
        row = db.scalar(
            select(AgentExecutionState).where(
                AgentExecutionState.conversation_id == conversation_id
            )
        )
        if row is not None and row.user_id != actor.id:
            raise ForbiddenError("You do not have permission to access this agent state.")
        return row

    @staticmethod
    def require_for_actor(
        db: Session, *, conversation_id: UUID, actor: User
    ) -> AgentExecutionState:
        row = AgentMemoryStore.get_for_actor(db, conversation_id=conversation_id, actor=actor)
        if row is None:
            raise NotFoundError("No persistent agent execution state found for this conversation.")
        return row

    @staticmethod
    def extract_resumable_entities(state_row: AgentExecutionState | None) -> dict[str, Any]:
        """Recover unfinished booking entities from saved AgentExecutionState cleanly."""
        if state_row is None:
            return {}
        raw = state_row.extracted_entities_json or {}
        if state_row.current_intent != AgentIntent.BOOK_APPOINTMENT.value and not raw.get(
            "_booking_open"
        ):
            return {}
        if state_row.approval_status in {"executed", "rejected"}:
            return {}

        recovered: dict[str, Any] = {"_prior_booking_active": True}
        for key in _PERSISTED_ENTITY_KEYS:
            if raw.get(key) is not None:
                recovered[key] = raw[key]
        return recovered

    @staticmethod
    def extract_carried_entities(state_row: AgentExecutionState | None) -> dict[str, Any]:
        """Care-flow state and announced-message ids survive across turns and intents."""
        if state_row is None:
            return {}
        raw = state_row.extracted_entities_json or {}
        keys = ("_flow", "_announced_msgs", "_remaining_reads", "_read_doctor", "_read_service")
        return {k: raw[k] for k in keys if raw.get(k) is not None}

    @staticmethod
    def save_state(
        db: Session,
        *,
        conversation_id: UUID,
        user_id: UUID,
        patient_id: UUID,
        journey_id: UUID | None,
        current_journey_stage: str | None,
        current_intent: str | None,
        current_task: str | None,
        extracted_entities: dict[str, Any],
        pending_action: dict[str, Any] | None,
        pending_proposal_id: UUID | None,
        approval_status: str,
        executed_tools: list[dict[str, Any]],
        tool_results: list[dict[str, Any]],
        last_successful_operation: str | None,
        remaining_subtasks: list[str],
        conversation_language: str,
        last_checkpoint_id: str | None = None,
    ) -> AgentExecutionState:
        clean_entities = {
            k: extracted_entities[k]
            for k in _PERSISTED_ENTITY_KEYS
            if extracted_entities.get(k) is not None
        }
        if approval_status in {"executed", "rejected"} or extracted_entities.get(
            "_booking_declined"
        ):
            clean_entities.pop("_booking_open", None)
            clean_entities.pop("_booking_flexible", None)
        elif current_intent == AgentIntent.BOOK_APPOINTMENT.value and (
            clean_entities.get("_doctor_id")
            or clean_entities.get("doctor_name")
            or clean_entities.get("department_or_specialisation")
        ):
            clean_entities["_booking_open"] = True
        row = db.scalar(
            select(AgentExecutionState).where(
                AgentExecutionState.conversation_id == conversation_id
            )
        )
        if row is None:
            row = AgentExecutionState(
                conversation_id=conversation_id,
                user_id=user_id,
                patient_id=patient_id,
            )
            db.add(row)

        row.journey_id = journey_id
        row.current_journey_stage = current_journey_stage
        row.current_intent = current_intent
        row.current_task = current_task
        row.extracted_entities_json = clean_entities
        row.pending_action_json = pending_action
        row.pending_proposal_id = pending_proposal_id
        row.approval_status = approval_status
        row.executed_tools_json = list(executed_tools)
        row.tool_results_json = list(tool_results)
        row.last_successful_operation = last_successful_operation
        row.remaining_subtasks_json = list(remaining_subtasks)
        row.conversation_language = conversation_language
        if last_checkpoint_id is not None:
            row.last_checkpoint_id = last_checkpoint_id

        db.flush()
        return row

    @staticmethod
    def sync_proposal_resolution(
        db: Session,
        *,
        conversation_id: UUID,
        approval_status: str,
        last_successful_operation: str | None = None,
        current_journey_stage: str | None = None,
        journey_id: UUID | None = None,
    ) -> None:
        """Keep persistent agent state aligned when UI confirm/reject endpoints execute."""
        row = db.scalar(
            select(AgentExecutionState).where(
                AgentExecutionState.conversation_id == conversation_id
            )
        )
        if row is None:
            return
        row.approval_status = approval_status
        row.pending_action_json = None
        if approval_status in {"executed", "rejected"}:
            row.remaining_subtasks_json = []
        if last_successful_operation is not None:
            row.last_successful_operation = last_successful_operation
        if current_journey_stage is not None:
            row.current_journey_stage = current_journey_stage
        if journey_id is not None:
            row.journey_id = journey_id
        db.flush()
