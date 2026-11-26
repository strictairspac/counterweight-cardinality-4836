from sqlalchemy import BigInteger, Column, Integer, String, Table
from .base import metadata


# One shared budget per shift.
#   granted  - slots admitted to batches in this shift (reservations)
#   issued   - queries actually authorised and sent (the deductions)
#   released - admitted slots handed back after a batch was interrupted
#   denied   - checks refused at admission because the budget was exhausted
# Available slots are `quota - granted + released`; the number of queries the
# shift has actually paid for is `issued`, and it never exceeds granted - released.
shift_quotas = Table(
    "shift_quotas", metadata,
    Column("shift_key", String(32), primary_key=True),
    Column("starts_at", BigInteger, nullable=False),
    Column("ends_at", BigInteger, nullable=False),
    Column("quota", Integer, nullable=False),
    Column("granted", Integer, nullable=False, default=0),
    Column("issued", Integer, nullable=False, default=0),
    Column("released", Integer, nullable=False, default=0),
    Column("denied", Integer, nullable=False, default=0),
    Column("updated_at", BigInteger, nullable=False),
)


# A batch's slice of its accepting shift's budget. Reconciliation per batch
# reads these counters; after a batch settles, granted - released == issued.
run_quotas = Table(
    "run_quotas", metadata,
    Column("run_id", Integer, primary_key=True),
    Column("shift_key", String(32), nullable=False, index=True),
    Column("quota", Integer, nullable=False),
    Column("planned", Integer, nullable=False),
    Column("granted", Integer, nullable=False, default=0),
    Column("issued", Integer, nullable=False, default=0),
    Column("released", Integer, nullable=False, default=0),
    Column("denied", Integer, nullable=False, default=0),
    Column("accepted_at", BigInteger, nullable=False),
    Column("updated_at", BigInteger, nullable=False),
)


# Append-only ledger: one row per query slot actually sent. The row is
# committed before the query is issued, so a zero count, a timeout or a
# crashed worker still leaves the deduction behind. `outcome` settles later.
query_charges = Table(
    "query_charges", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", Integer, nullable=False, index=True),
    Column("shift_key", String(32), nullable=False, index=True),
    Column("ordinal", Integer, nullable=False),
    Column("check_code", String(24), nullable=False),
    Column("mass", String(24), nullable=False),
    Column("slot", String(24), nullable=False),
    Column("outcome", String(16), nullable=False),
    Column("actual", Integer, nullable=True),
    Column("detail", String(160), nullable=True),
    Column("created_at", BigInteger, nullable=False),
    Column("settled_at", BigInteger, nullable=True),
)
