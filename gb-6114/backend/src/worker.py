import logging
import time

from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from src.config.resources import cache, engine
from src.services.execution import JobFailure, fail, service_one
from src.services.quotas import sweep_stale

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("worker")

SWEEP_INTERVAL = 30


def check():
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    heartbeat = cache.get("workbench:heartbeat")
    return heartbeat is not None and time.time() - float(heartbeat) < 90


def work():
    last_sweep = 0
    while True:
        try:
            cache.set("workbench:heartbeat", time.time(), ex=90)
            if time.time() - last_sweep > SWEEP_INTERVAL:
                last_sweep = time.time()
                recovered = sweep_stale(stale_after=3600)
                if recovered:
                    logger.warning("Recovered interrupted batches: %s", recovered)
            try:
                if service_one():
                    continue
            except JobFailure as exc:
                logger.exception("Execution %s failed", exc.run_id)
                fail(exc)
                continue
            cache.blpop("workbench:wake", timeout=1)
        except (RedisError, SQLAlchemyError):
            logger.exception("Worker connection unavailable")
            time.sleep(2)


if __name__ == "__main__":
    work()
