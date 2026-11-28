"""Append-only audit trail: who read or changed clinical and account data, and from where."""

from contextvars import ContextVar

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog

# Set per request by a middleware in main.py.
client_ip: ContextVar[str | None] = ContextVar("client_ip", default=None)


async def audit(
    db: AsyncSession,
    actor_user_id: int | None,
    action: str,
    entity: str,
    entity_id: int | str | None,
    detail: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_user_id=actor_user_id,
            action=action,
            entity=entity,
            entity_id=str(entity_id) if entity_id is not None else None,
            detail=detail or {},
            ip=client_ip.get(),
        )
    )
