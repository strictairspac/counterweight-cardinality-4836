from time import time

from fastapi import HTTPException
from sqlalchemy import insert, select

from src.constants.job_state import JobState
from src.domain.inputs import planned_queries
from src.domain.scenario import CONFIG
from src.models.cases import cases
from src.models.runs import runs
from . import audit, cases as case_service, quotas


def query():
    return select(runs, cases.c.title.label("case_title")).join(cases, cases.c.id == runs.c.case_id)


def _with_quota(db, entries):
    mapping = quotas.quotas_for(db, [entry["id"] for entry in entries])
    for entry in entries:
        entry["quota"] = mapping.get(entry["id"])
    return entries


def get(db, run_id):
    run = db.execute(query().where(runs.c.id == run_id)).mappings().first()
    if run is None:
        raise HTTPException(404, "执行批次不存在")
    return _with_quota(db, [dict(run)])[0]


def list_entries(db):
    entries = [dict(row) for row in db.execute(query().order_by(runs.c.id.desc()).limit(100)).mappings()]
    return _with_quota(db, entries)


def enqueue(db, case_id, parameter, actor):
    if parameter > CONFIG["max_parameter"]:
        raise HTTPException(422, f"参数不能超过 {CONFIG['max_parameter']}")
    entry = case_service.get(db, case_id)
    try:
        planned = planned_queries(entry["payload"])
    except ValueError:
        # A batch whose payload no longer parses fails in the worker; it still
        # belongs to the accepting shift but needs no measurement slots.
        planned = 0
    accepted_at = int(time())
    change = db.execute(insert(runs).values(
        case_id=case_id, status=JobState.QUEUED, parameter=parameter, actor=actor, created_at=accepted_at
    ))
    run_id = change.inserted_primary_key[0]
    # Reserve the batch's query slots from the accepting shift in the same
    # transaction that accepts it, so concurrent batches cannot oversubscribe.
    quotas.reserve(db, run_id, planned, accepted_at)
    audit.record(db, "enqueue", actor, "run", run_id)
    return get(db, run_id)
