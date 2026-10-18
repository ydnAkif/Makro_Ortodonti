"""Persist monthly delivery leases so a busy queue or restart cannot lose work."""

from datetime import datetime, timedelta, timezone
from sqlalchemy.dialects.sqlite import insert
from app.extensions import db
from app.models.models import DispatchRun


def claim_dispatch(period: str) -> bool:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    lease = now + timedelta(minutes=30)
    statement = insert(DispatchRun).values(
        period=period, state="running", attempts=1, lease_until=lease, created_at=now, updated_at=now
    )
    claim = statement.on_conflict_do_update(
        index_elements=["period"],
        set_={
            "state": "running",
            "attempts": DispatchRun.attempts + 1,
            "lease_until": lease,
            "updated_at": now,
            "last_error": None,
        },
        where=db.or_(
            DispatchRun.state.in_(["pending", "failed"]),
            db.and_(DispatchRun.state == "running", DispatchRun.lease_until <= now),
        ),
    ).returning(DispatchRun.period)
    claimed = db.session.scalar(claim) is not None
    db.session.commit()
    return claimed


def finish_dispatch(period: str, successful: bool, error: str | None = None) -> None:
    row = db.session.get(DispatchRun, period)
    if row:
        row.state = "completed" if successful else "pending"
        row.last_error = error
        row.lease_until = None
        db.session.commit()


def renew_dispatch(period: str) -> None:
    row = db.session.get(DispatchRun, period)
    if row and row.state == "running":
        row.lease_until = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=30)
        db.session.commit()
