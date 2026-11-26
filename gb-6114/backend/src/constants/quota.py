from enum import StrEnum


class ChargeOutcome(StrEnum):
    """Lifecycle of one authorised measurement in the shift ledger."""

    PENDING = "pending"
    MEASURED = "measured"
    FAILED = "failed"


class QueryKind(StrEnum):
    """How a requested check was settled in the capacity evidence."""

    MEASURED = "实测结果"
    FAILED = "查库失败"
    DENIED = "额度不足"
