from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.plates import PlateForm, activate, active_plate, catalogue, examples_for, plate, register

router = APIRouter(prefix="/cue-plates", tags=["Cue sample plate versions"])


@router.get("")
def list_plates(_user=Depends(allow())):
    with transaction() as conn:
        return {"plates": catalogue(conn), "active": active_plate(conn)}


@router.post("", status_code=201)
def create_plate(form: PlateForm, user=Depends(allow("admin"))):
    with transaction() as conn:
        return register(conn, form, user["username"])


@router.get("/{code}")
def plate_detail(code: str, _user=Depends(allow())):
    with transaction() as conn:
        return {**plate(conn, code), "examples": examples_for(conn, code)}


@router.post("/{code}/activate", status_code=200)
def activate_plate(code: str, user=Depends(allow("admin"))):
    with transaction() as conn:
        return activate(conn, code, user["username"])
