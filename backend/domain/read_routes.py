from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from core.jobs import enqueue
from domain.arrangements import active
from domain.evidence import reading
from domain.witnesses import WitnessForm, present

router = APIRouter(prefix="/scenes", tags=["Cue checking and witnessed flag order"])


@router.post("/{code}/reading", status_code=202)
def start_reading(code: str, _user=Depends(allow("operator"))):
    with transaction() as conn:
        return enqueue(conn, "simulate_classroom_cue", {"code": code, "turn_id": active(conn, code)["id"]})


@router.get("/{code}/reading")
def report(code: str, _user=Depends(allow())):
    with transaction() as conn:
        return reading(conn, active(conn, code)["id"])


@router.post("/{code}/witness", status_code=201)
def confirm_visual_order(code: str, form: WitnessForm, user=Depends(allow("admin"))):
    with transaction() as conn:
        return present(conn, code, form, user["username"])
