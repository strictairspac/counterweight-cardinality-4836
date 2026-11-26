"""Shift-level budget for database measurements.

The budget is counted in query slots, never in batches, so concurrent batches
cannot oversubscribe it:

* Enqueue reserves slots from the accepting shift (``granted``).
* Each measurement is authorised and the slot is committed to the ledger
  before the query is sent (``issued``). A zero count, a timeout or a crashed
  worker therefore still leaves the deduction in place.
* When a batch is interrupted, every granted slot it never sent is returned to
  the shift (``released``); only genuinely issued queries stay charged.
* Checks that cannot be admitted are settled as 额度不足 and still appear in
  the capacity evidence.

Counters obey one invariant per shift:
``issued <= granted - released <= quota`` and, summed over batches,
``sum(run.issued) == shift.issued``.
"""

from time import time

from sqlalchemy import and_, insert, select, update
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError

from src.config.resources import engine
from src.config.settings import SHIFT_QUERY_QUOTA
from src.constants.quota import ChargeOutcome, QueryKind
from src.domain import shift as shift_window
from src.models.shifts import query_charges, run_quotas, shift_quotas


def _insert_shift_if_missing(db, values):
    if db.dialect.name == "postgresql":
        statement = pg_insert(shift_quotas).values(**values).on_conflict_do_nothing(
            index_elements=[shift_quotas.c.shift_key]
        )
    else:
        statement = mysql_insert(shift_quotas).values(**values).on_duplicate_key_update(
            shift_key=shift_quotas.c.shift_key
        )
    db.execute(statement)


def reserve(db, run_id, planned, accepted_at):
    """Reserve up to `planned` query slots for a just-accepted batch.

    Called inside the enqueue transaction and serialised by the shift row lock.
    Returns the batch's quota counters.
    """
    now = int(time())
    key, starts_at, ends_at = shift_window.window(accepted_at)
    _insert_shift_if_missing(db, {
        "shift_key": key, "starts_at": starts_at, "ends_at": ends_at,
        "quota": SHIFT_QUERY_QUOTA, "granted": 0, "issued": 0, "released": 0,
        "denied": 0, "updated_at": now,
    })
    record = db.execute(
        select(shift_quotas).where(shift_quotas.c.shift_key == key).with_for_update()
    ).mappings().one()
    if db.execute(select(run_quotas.c.run_id).where(run_quotas.c.run_id == run_id)).first():
        row = db.execute(select(run_quotas).where(run_quotas.c.run_id == run_id)).mappings().one()
        return dict(row)
    available = max(0, record["quota"] - record["granted"] + record["released"])
    granted = min(planned, available)
    denied = planned - granted
    db.execute(insert(run_quotas).values(
        run_id=run_id, shift_key=key, quota=record["quota"], planned=planned,
        granted=granted, issued=0, released=0, denied=denied,
        accepted_at=accepted_at, updated_at=now,
    ))
    db.execute(update(shift_quotas).where(shift_quotas.c.shift_key == key).values(
        granted=record["granted"] + granted,
        denied=record["denied"] + denied,
        updated_at=now,
    ))
    return {
        "run_id": run_id, "shift_key": key, "quota": record["quota"],
        "planned": planned, "granted": granted, "issued": 0,
        "released": 0, "denied": denied, "accepted_at": accepted_at,
    }


def _authorize(run_id, check, ordinal):
    """Atomically consume one granted slot and write the ledger row.

    Committed immediately, before the query is sent, so the deduction cannot
    be rolled back when the batch later fails.
    """
    now = int(time())
    with engine.begin() as db:
        gate = db.execute(update(run_quotas).where(and_(
            run_quotas.c.run_id == run_id,
            run_quotas.c.issued + run_quotas.c.released < run_quotas.c.granted,
        )).values(issued=run_quotas.c.issued + 1, updated_at=now))
        if gate.rowcount == 0:
            return None
        key = db.scalar(select(run_quotas.c.shift_key).where(run_quotas.c.run_id == run_id))
        charge_id = db.execute(insert(query_charges).values(
            run_id=run_id, shift_key=key, ordinal=ordinal,
            check_code=check.code, mass=check.mass, slot=check.slot,
            outcome=ChargeOutcome.PENDING, created_at=now,
        )).inserted_primary_key[0]
        db.execute(update(shift_quotas).where(shift_quotas.c.shift_key == key).values(
            issued=shift_quotas.c.issued + 1, updated_at=now,
        ))
        return charge_id


def _settle(charge_id, outcome, detail, actual):
    with engine.begin() as db:
        db.execute(update(query_charges).where(query_charges.c.id == charge_id).values(
            outcome=outcome, detail=detail, actual=actual, settled_at=int(time()),
        ))


def _failure_reason(exc, timeout_ms):
    text = str(exc)
    if "3024" in text or "timeout" in text.lower() or "timed out" in text.lower():
        return f"查询超时（{timeout_ms} ms）"
    return "查库失败"


class QuotaMeter:
    """Authorises one measurement at a time and reports how it settled."""

    def __init__(self, run_id, timeout_ms):
        self.run_id = run_id
        self.timeout_ms = timeout_ms

    def measure(self, check, ordinal, count):
        charge_id = _authorize(self.run_id, check, ordinal)
        if charge_id is None:
            return QueryKind.DENIED, None, "班次额度已用完"
        try:
            actual = count()
        except SQLAlchemyError as exc:
            # A database-level failure on an already-sent query settles as
            # 查库失败; the slot stays charged. A non-database error is a
            # programming fault and must interrupt the batch instead, so its
            # unused quota can be released.
            reason = _failure_reason(exc, self.timeout_ms)
            _settle(charge_id, ChargeOutcome.FAILED, reason, None)
            return QueryKind.FAILED, None, reason
        _settle(charge_id, ChargeOutcome.MEASURED, None, actual)
        return QueryKind.MEASURED, actual, None


def release(db, run_id, now):
    """Return a batch's unused granted slots to its shift. Returns the count.

    Any ledger row still pending means its query was authorised but its result
    never came back (the batch was interrupted); it stays charged and is
    settled as 查库失败 so the evidence reflects the unknown outcome.
    """
    row = db.execute(
        select(run_quotas).where(run_quotas.c.run_id == run_id).with_for_update()
    ).mappings().first()
    if row is None:
        return 0
    db.execute(update(query_charges).where(and_(
        query_charges.c.run_id == run_id,
        query_charges.c.outcome == ChargeOutcome.PENDING,
    )).values(outcome=ChargeOutcome.FAILED, detail="批次中断，查询结果未知", settled_at=now))
    unused = row["granted"] - row["issued"] - row["released"]
    if unused <= 0:
        return 0
    db.execute(update(run_quotas).where(run_quotas.c.run_id == run_id).values(
        released=row["released"] + unused, updated_at=now,
    ))
    db.execute(update(shift_quotas).where(shift_quotas.c.shift_key == row["shift_key"]).values(
        released=shift_quotas.c.released + unused, updated_at=now,
    ))
    return unused


def sweep_candidates(db, now, stale_after):
    """Batch ids that look abandoned: RUNNING with no quota activity for a while.

    The caller holds the rows and is responsible for releasing/failing them.
    """
    from src.constants.job_state import JobState
    from src.models.runs import runs

    return db.execute(
        select(runs.c.id)
        .join(run_quotas, run_quotas.c.run_id == runs.c.id)
        .where(runs.c.status == JobState.RUNNING, run_quotas.c.updated_at < now - stale_after)
        .with_for_update(skip_locked=True)
    ).scalars().all()


def sweep_stale(stale_after):
    """Fail batches whose worker vanished and return their unused slots.

    A batch is stale when it is RUNNING and its quota row has not been touched
    for `stale_after` seconds, which means no measurement is in flight. The
    slot already sent for a query in flight stays charged; only slots never
    issued are returned to the shift.
    """
    from src.constants.job_state import JobState
    from src.models.runs import runs
    from src.services.audit import record

    now = int(time())
    recovered = []
    with engine.begin() as db:
        for run_id in sweep_candidates(db, now, stale_after):
            release(db, run_id, now)
            db.execute(update(runs).where(runs.c.id == run_id).values(
                status=JobState.FAILED,
                failure="批次执行中断，未使用的查库额度已退回",
                finished_at=now,
            ))
            record(db, str(JobState.FAILED), "worker", "run", run_id)
            recovered.append(run_id)
    return recovered


# --------------------------------------------------------------------------
# Read models for the shift ledger, the capacity evidence and reconciliation.

def _shift_view(row):
    return {
        "shift_key": row["shift_key"],
        "starts_at": row["starts_at"],
        "ends_at": row["ends_at"],
        "quota": row["quota"],
        "granted": row["granted"],
        "issued": row["issued"],
        "released": row["released"],
        "denied": row["denied"],
        "available": max(0, row["quota"] - row["granted"] + row["released"]),
    }


def _blank_shift(key, now):
    _, starts_at, ends_at = shift_window.window(now)
    return {
        "shift_key": key, "starts_at": starts_at, "ends_at": ends_at,
        "quota": SHIFT_QUERY_QUOTA, "granted": 0, "issued": 0,
        "released": 0, "denied": 0, "available": SHIFT_QUERY_QUOTA,
    }


def get_shift(db, key):
    row = db.execute(select(shift_quotas).where(shift_quotas.c.shift_key == key)).mappings().first()
    return _shift_view(row) if row else _blank_shift(key, int(time()))


def list_shifts(db, limit=24):
    rows = db.execute(
        select(shift_quotas).order_by(shift_quotas.c.starts_at.desc()).limit(limit)
    ).mappings()
    return [_shift_view(row) for row in rows]


def batches(db, key):
    rows = db.execute(
        select(run_quotas).where(run_quotas.c.shift_key == key).order_by(run_quotas.c.run_id)
    ).mappings()
    return [{
        "run_id": row["run_id"],
        "planned": row["planned"],
        "granted": row["granted"],
        "issued": row["issued"],
        "released": row["released"],
        "denied": row["denied"],
        "charged": row["issued"],
        "accepted_at": row["accepted_at"],
    } for row in rows]


def quota_of(db, run_id):
    row = db.execute(select(run_quotas).where(run_quotas.c.run_id == run_id)).mappings().first()
    return _batch_quota(row) if row else None


def _batch_quota(row):
    return {
        "shift_key": row["shift_key"],
        "quota": row["quota"],
        "planned": row["planned"],
        "granted": row["granted"],
        "issued": row["issued"],
        "released": row["released"],
        "denied": row["denied"],
        "charged": row["issued"],
    }


def quotas_for(db, run_ids):
    if not run_ids:
        return {}
    rows = db.execute(select(run_quotas).where(run_quotas.c.run_id.in_(run_ids))).mappings().all()
    return {row["run_id"]: _batch_quota(row) for row in rows}


_OUTCOME_LABEL = {
    ChargeOutcome.PENDING: "待结算",
    ChargeOutcome.MEASURED: "实测结果",
    ChargeOutcome.FAILED: "查库失败",
}


def ledger(db, run_id):
    rows = db.execute(
        select(query_charges).where(query_charges.c.run_id == run_id).order_by(query_charges.c.ordinal)
    ).mappings()
    return [{
        "ordinal": row["ordinal"],
        "复检号": row["check_code"],
        "重量档": row["mass"],
        "槽宽档": row["slot"],
        "扣次状态": "已扣",
        "结果": _OUTCOME_LABEL.get(row["outcome"], row["outcome"]),
        "实测条数": row["actual"],
        "说明": row["detail"],
        "扣次时间": row["created_at"],
        "结算时间": row["settled_at"],
    } for row in rows]
