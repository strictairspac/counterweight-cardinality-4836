from pydantic import BaseModel


class ShiftView(BaseModel):
    shift_key: str
    starts_at: int
    ends_at: int
    quota: int
    granted: int
    issued: int
    released: int
    denied: int
    available: int


class BatchQuota(BaseModel):
    run_id: int
    planned: int
    granted: int
    issued: int
    released: int
    denied: int
    charged: int
    accepted_at: int


class ShiftReconciliation(BaseModel):
    shift: ShiftView
    batches: list[BatchQuota]
    charged_total: int
    matches: bool
