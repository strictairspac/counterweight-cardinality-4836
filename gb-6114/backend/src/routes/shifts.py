from time import time

from fastapi import APIRouter, Depends, HTTPException

from src.config.resources import engine
from src.controllers.access import identity
from src.domain import shift as shift_window
from src.schemas.quotas import ShiftReconciliation, ShiftView
from src.services import quotas

router = APIRouter(prefix="/shifts", tags=["Quotas"])


@router.get("", response_model=list[ShiftView], dependencies=[Depends(identity)])
def list_shifts():
    with engine.connect() as db:
        return quotas.list_shifts(db)


@router.get("/current", response_model=ShiftView, dependencies=[Depends(identity)])
def current_shift():
    with engine.connect() as db:
        return quotas.get_shift(db, shift_window.current(int(time())))


@router.get("/{shift_key}", response_model=ShiftReconciliation, dependencies=[Depends(identity)])
def reconcile(shift_key: str):
    with engine.connect() as db:
        shift = quotas.get_shift(db, shift_key)
        if not shift["granted"] and not shift["issued"] and not shift["denied"]:
            raise HTTPException(404, "班次不存在")
        batches = quotas.batches(db, shift_key)
        charged = sum(batch["charged"] for batch in batches)
        return {
            "shift": shift,
            "batches": batches,
            "charged_total": charged,
            "matches": charged == shift["issued"],
        }
