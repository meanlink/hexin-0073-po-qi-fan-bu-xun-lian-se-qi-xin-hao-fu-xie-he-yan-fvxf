from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.arrangements import LayoutForm, arrange
from domain.catalog import SceneForm, cards, deck, register
from domain.plates import active_plate, examples_for
from domain.witnesses import catalogue

router = APIRouter(tags=["Synthetic canvas signals"])


@router.get("/decks/{code}")
def flag_stock(code: str, _user=Depends(allow())):
    with transaction() as conn:
        return {**deck(conn, code), "flags": cards(conn, code)}


@router.get("/teaching-cues")
def classroom_references(_user=Depends(allow())):
    with transaction() as conn:
        current = active_plate(conn)
        return {"plate_code": current["code"], "label": current["label"],
                "examples": examples_for(conn, current["code"])}


@router.post("/scenes", status_code=201)
def start_scene(form: SceneForm, _user=Depends(allow("admin"))):
    with transaction() as conn:
        return register(conn, form)


@router.get("/scenes/{code}")
def scene_history(code: str, _user=Depends(allow())):
    with transaction() as conn:
        return catalogue(conn, code)


@router.post("/scenes/{code}/arrangements", status_code=201)
def arrange_flags(code: str, form: LayoutForm, user=Depends(allow("operator"))):
    with transaction() as conn:
        return arrange(conn, code, form, user["username"])
