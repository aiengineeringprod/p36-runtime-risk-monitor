"""PostgreSQL store. Every run write happens inside one transaction that holds a row lock on the run.

Tables: runs (summary and status), events (append-only per run), alerts (deduplicated per run),
idempotency (one record per tenant key, with the request fingerprint and stored result) and
audit_events (append-only; production should also revoke UPDATE and DELETE on it).
Arguments are never stored. Event content is the redacted, bounded excerpt.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, Integer, String, UniqueConstraint, func, select, text
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .contracts import AlertView, RunView, StoredEvent
from .store import IngestPlan, Planner, RunState


class Base(DeclarativeBase):
    pass


class RunRow(Base):
    __tablename__ = "runs"

    tenant_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    caller_id: Mapped[str] = mapped_column(String(80))
    agent_id: Mapped[str] = mapped_column(String(64))
    purpose: Mapped[str] = mapped_column(String(200))
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)


class EventRow(Base):
    __tablename__ = "events"
    __table_args__ = (UniqueConstraint("tenant_id", "run_id", "event_id", name="uq_event_per_run"),)

    pk: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(80), index=True)
    run_id: Mapped[str] = mapped_column(String(64))
    event_id: Mapped[str] = mapped_column(String(64))
    seq: Mapped[int] = mapped_column(Integer)
    record: Mapped[dict[str, Any]] = mapped_column(JSONB)


class AlertRow(Base):
    __tablename__ = "alerts"
    __table_args__ = (UniqueConstraint("tenant_id", "run_id", "detector", "dedupe_key", name="uq_alert_per_run"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), index=True)
    run_id: Mapped[str] = mapped_column(String(64))
    detector: Mapped[str] = mapped_column(String(64))
    dedupe_key: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    record: Mapped[dict[str, Any]] = mapped_column(JSONB)


class IdempotencyRow(Base):
    __tablename__ = "idempotency"

    tenant_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditRow(Base):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), index=True)
    caller_id: Mapped[str] = mapped_column(String(80), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    event: Mapped[dict[str, Any]] = mapped_column(JSONB)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


class Store:
    def __init__(self, url: str):
        self.engine: AsyncEngine = create_async_engine(url, pool_pre_ping=True)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def initialize(self) -> None:
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    async def ready(self) -> None:
        async with self.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    async def close(self) -> None:
        await self.engine.dispose()

    async def mutate_run(self, tenant_id: str, run_id: str, idempotency_key: str, planner: Planner) -> Any:
        async with self.sessions() as session, session.begin():
            row = (
                await session.execute(
                    select(RunRow).where(RunRow.tenant_id == tenant_id, RunRow.run_id == run_id).with_for_update()
                )
            ).scalar_one_or_none()
            if row is None:
                now = datetime.now(UTC)
                await session.execute(
                    insert(RunRow)
                    .values(
                        tenant_id=tenant_id, run_id=run_id, caller_id="", agent_id="", purpose="",
                        correlation_id=None, status="monitoring", created_at=now, updated_at=now, summary=None,
                    )
                    .on_conflict_do_nothing(index_elements=["tenant_id", "run_id"])
                )
                row = (
                    await session.execute(
                        select(RunRow).where(RunRow.tenant_id == tenant_id, RunRow.run_id == run_id).with_for_update()
                    )
                ).scalar_one()
            state = await self._load_state(session, row)
            idem_row = await session.get(IdempotencyRow, (tenant_id, idempotency_key))
            idem = (idem_row.fingerprint, idem_row.result) if idem_row else None
            if row.summary is None:
                state = None
            plan: IngestPlan = planner(state, idem)
            if plan.writes:
                await self._apply(session, plan)
            return plan.result

    async def _load_state(self, session, row: RunRow) -> RunState | None:
        if row.summary is None:
            return None
        events = (
            (
                await session.execute(
                    select(EventRow)
                    .where(EventRow.tenant_id == row.tenant_id, EventRow.run_id == row.run_id)
                    .order_by(EventRow.seq)
                )
            )
            .scalars()
            .all()
        )
        alerts = (
            (
                await session.execute(
                    select(AlertRow)
                    .where(AlertRow.tenant_id == row.tenant_id, AlertRow.run_id == row.run_id)
                    .order_by(AlertRow.created_at)
                )
            )
            .scalars()
            .all()
        )
        keys = {f"{alert.detector}|{alert.dedupe_key}" for alert in alerts}
        return RunState(
            tenant_id=row.tenant_id,
            run_id=row.run_id,
            caller_id=row.caller_id,
            agent_id=row.agent_id,
            purpose=row.purpose,
            correlation_id=row.correlation_id,
            status=row.status,
            created_at=_aware(row.created_at),
            updated_at=_aware(row.updated_at),
            events=[StoredEvent.model_validate(item.record) for item in events],
            alerts=[AlertView.model_validate(item.record) for item in alerts],
            alert_keys=keys,
            view=RunView.model_validate(row.summary),
        )

    async def _apply(self, session, plan: IngestPlan) -> None:
        state = plan.run
        assert state is not None and state.view is not None
        row = await session.get(RunRow, (state.tenant_id, state.run_id))
        assert row is not None
        row.caller_id = state.caller_id
        row.agent_id = state.agent_id
        row.purpose = state.purpose
        row.correlation_id = state.correlation_id
        row.status = state.status
        row.updated_at = state.updated_at
        row.summary = state.view.model_dump(mode="json")
        for event in plan.new_events:
            session.add(
                EventRow(
                    tenant_id=state.tenant_id,
                    run_id=state.run_id,
                    event_id=event.event_id,
                    seq=event.seq,
                    record=event.model_dump(mode="json", exclude={"scores", "risk"}),
                )
            )
        for alert in plan.new_alerts:
            session.add(
                AlertRow(
                    id=alert.id,
                    tenant_id=state.tenant_id,
                    run_id=state.run_id,
                    detector=alert.detector,
                    dedupe_key=alert.evidence.get("dedupe_key", alert.id),
                    status=alert.status,
                    created_at=alert.created_at,
                    record=alert.model_dump(mode="json"),
                )
            )
        if plan.idempotency_key and plan.fingerprint is not None:
            session.add(
                IdempotencyRow(
                    tenant_id=state.tenant_id,
                    idempotency_key=plan.idempotency_key,
                    fingerprint=plan.fingerprint,
                    result=plan.stored_result or {},
                )
            )
        if plan.audit:
            session.add(
                AuditRow(
                    id=plan.audit["id"],
                    tenant_id=state.tenant_id,
                    caller_id=plan.audit["caller_id"],
                    created_at=_aware(datetime.fromisoformat(plan.audit["created_at"])),
                    event=plan.audit,
                )
            )

    async def find_idempotent(self, tenant_id: str, idempotency_key: str) -> tuple[str, dict[str, Any]] | None:
        async with self.sessions() as session:
            row = await session.get(IdempotencyRow, (tenant_id, idempotency_key))
        return (row.fingerprint, row.result) if row else None

    async def get_run_state(self, tenant_id: str, run_id: str) -> RunState | None:
        async with self.sessions() as session:
            row = await session.get(RunRow, (tenant_id, run_id))
            return await self._load_state(session, row) if row else None

    async def list_run_views(self, tenant_id: str, limit: int = 50) -> list[RunView]:
        async with self.sessions() as session:
            rows = (
                (
                    await session.execute(
                        select(RunRow)
                        .where(RunRow.tenant_id == tenant_id, RunRow.summary.is_not(None))
                        .order_by(RunRow.updated_at.desc())
                        .limit(limit)
                    )
                )
                .scalars()
                .all()
            )
        return [RunView.model_validate(row.summary) for row in rows]

    async def list_alerts(self, tenant_id: str, run_id: str | None = None, limit: int = 100) -> list[AlertView]:
        query = select(AlertRow).where(AlertRow.tenant_id == tenant_id)
        if run_id is not None:
            query = query.where(AlertRow.run_id == run_id)
        query = query.order_by(AlertRow.created_at.desc()).limit(limit)
        async with self.sessions() as session:
            rows = (await session.execute(query)).scalars().all()
        return [AlertView.model_validate(row.record) for row in rows]

    async def acknowledge_alert(self, tenant_id: str, alert_id: str, caller_id: str, at: datetime) -> AlertView | None:
        async with self.sessions() as session, session.begin():
            row = await session.get(AlertRow, alert_id)
            if row is None or row.tenant_id != tenant_id:
                return None
            if row.status == "open":
                record = AlertView.model_validate(row.record).model_copy(
                    update={"status": "acknowledged", "acknowledged_by": caller_id, "acknowledged_at": at}
                )
                row.status = "acknowledged"
                row.record = record.model_dump(mode="json")
            return AlertView.model_validate(row.record)

    async def append_audit(self, tenant_id: str, event: dict[str, Any]) -> None:
        async with self.sessions() as session, session.begin():
            session.add(
                AuditRow(
                    id=event["id"],
                    tenant_id=tenant_id,
                    caller_id=event["caller_id"],
                    created_at=_aware(datetime.fromisoformat(event["created_at"])),
                    event=event,
                )
            )

    async def list_audit(self, tenant_id: str, caller_id: str | None, limit: int = 100) -> list[dict[str, Any]]:
        query = select(AuditRow).where(AuditRow.tenant_id == tenant_id)
        if caller_id is not None:
            query = query.where(AuditRow.caller_id == caller_id)
        query = query.order_by(AuditRow.created_at.desc()).limit(limit)
        async with self.sessions() as session:
            rows = (await session.execute(query)).scalars().all()
        return [row.event for row in rows]
