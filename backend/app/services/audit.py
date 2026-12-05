"""Append-only audit trail: who read or changed clinical and account data, and from where."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog

# Set per request by a middleware in main.py.
client_ip: ContextVar[str | None] = ContextVar("client_ip", default=None)

# Product review 4.1: a receptionist works through the doctor's own endpoints. While
# set, the audit trail names the receptionist as the actor and keeps the doctor in the
# detail, so "who marked this patient a no-show" always has a true answer.
_desk_actor: ContextVar[int | None] = ContextVar("desk_actor", default=None)


@contextmanager
def on_behalf(desk_user_id: int) -> Iterator[None]:
    token = _desk_actor.set(desk_user_id)
    try:
        yield
    finally:
        _desk_actor.reset(token)


async def audit(
    db: AsyncSession,
    actor_user_id: int | None,
    action: str,
    entity: str,
    entity_id: int | str | None,
    detail: dict | None = None,
) -> None:
    desk = _desk_actor.get()
    if desk is not None:
        detail = {**(detail or {}), "on_behalf_of": actor_user_id}
        actor_user_id = desk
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
