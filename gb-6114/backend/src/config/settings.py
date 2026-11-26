import os

DATABASE_URL = os.environ["DATABASE_URL"]
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")
JWT_SECRET = os.environ["JWT_SECRET"]
DEMO_PASSWORD = os.environ["DEMO_PASSWORD"]
SEED_DEMO = os.environ.get("SEED_DEMO", "true").lower() == "true"


def _number(name, default, low, high):
    try:
        value = int(os.environ.get(name, default))
    except (TypeError, ValueError):
        value = default
    return min(max(value, low), high)


# Every shift gets one shared budget of database measurements. The budget is
# counted per query slot, not per batch, so concurrent batches cannot oversubscribe.
SHIFT_HOURS = _number("SHIFT_HOURS", 8, 1, 24)
SHIFT_QUERY_QUOTA = _number("SHIFT_QUERY_QUOTA", 6, 0, 2400)
# A measurement slower than this counts as a failed query and still consumes a slot.
PROBE_TIMEOUT_MS = _number("PROBE_TIMEOUT_MS", 5000, 1, 60000)
