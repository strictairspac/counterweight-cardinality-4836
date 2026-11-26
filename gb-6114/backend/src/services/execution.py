import logging
from time import time

from sqlalchemy import select, update

from src.config.resources import engine
from src.config.settings import PROBE_TIMEOUT_MS
from src.constants.job_state import JobState
from src.domain import scenario
from src.models.cases import cases
from src.models.runs import runs
from src.models.shifts import run_quotas
from src.services.audit import record
from src.services.quotas import QuotaMeter, release
from src.utils.serial import content_digest

logger = logging.getLogger(__name__)


def service_one():
    with engine.begin() as db:
        statement = (
            select(runs).where(runs.c.status == JobState.QUEUED).order_by(runs.c.id)
            .limit(1).with_for_update(skip_locked=True)
        )
        task = db.execute(statement).mappings().first()
        if task is None:
            return False
        # Mark the batch running so an interrupted worker leaves a trace, and
        # refresh its quota heartbeat so the stale-batch sweeper skips it. Then
        # release the lock: each query commits its own charge on a short
        # transaction while the run row is not held.
        db.execute(update(runs).where(runs.c.id == task["id"]).values(status=JobState.RUNNING))
        db.execute(update(run_quotas).where(run_quotas.c.run_id == task["id"]).values(updated_at=int(time())))
    return _execute(task)


def _execute(task):
    run_id = task["id"]
    with engine.begin() as db:
        payload = db.scalar(select(cases.c.payload).where(cases.c.id == task["case_id"]))
        try:
            result = scenario.run(payload, task["parameter"], db, QuotaMeter(run_id, PROBE_TIMEOUT_MS))
            output = {"status": JobState.DONE, "result": result, "digest": content_digest(result)}
        except Exception as exc:
            # Let the failed database transaction roll back before persisting the error.
            raise JobFailure(run_id, exc) from exc
        # A successful batch keeps every granted slot it issued; return the rest.
        release(db, run_id, int(time()))
        finish(db, run_id, output)
    return True


class JobFailure(Exception):
    def __init__(self, run_id, cause):
        super().__init__(str(cause))
        self.run_id = run_id
        self.cause = cause


def fail(job_failure):
    with engine.begin() as db:
        run_id = job_failure.run_id
        statement = select(runs.c.status).where(runs.c.id == run_id).with_for_update()
        if db.scalar(statement) not in (JobState.QUEUED, JobState.RUNNING):
            return
        cause = job_failure.cause
        if isinstance(cause, (ValueError, TypeError, KeyError, OverflowError)):
            reason = str(cause) or "输入资料或批次参数不符合要求"
        else:
            reason = "处理失败，请检查 worker 日志"
        # An interrupted batch gives back every granted slot it never sent.
        release(db, run_id, int(time()))
        finish(db, run_id, {"status": JobState.FAILED, "failure": reason[:320]})


def finish(db, run_id, output):
    db.execute(update(runs).where(runs.c.id == run_id).values(**output, finished_at=int(time())))
    record(db, str(output["status"]), "worker", "run", run_id)
