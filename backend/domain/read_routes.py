from fastapi import APIRouter, Depends
from psycopg.errors import UniqueViolation

from core.access import allow
from core.db import transaction
from core.jobs import enqueue
from core.errors import DomainError
from domain.arrangements import active
from domain.evidence import reading_for, readings_for_turn
from domain.plates import active_plate
from domain.witnesses import WitnessForm, present

router = APIRouter(prefix="/scenes", tags=["Cue checking and witnessed flag order"])


@router.post("/{code}/reading", status_code=202)
def start_reading(code: str, user=Depends(allow("operator"))):
    with transaction() as conn:
        turn = active(conn, code)
        plate_row = active_plate(conn)
        # Idempotent rerun: an existing slip for this exact layout+plate is returned,
        # no new record and no new job, class and confidence stay untouched.
        existing = conn.execute(
            "SELECT turn_id FROM cue_readings WHERE turn_id=%s AND plate_code=%s",
            (turn["id"], plate_row["code"]),
        ).fetchone()
        if existing is not None:
            return {
                "job_id": None,
                "status": "already_scored",
                "turn_id": turn["id"],
                "plate_code": plate_row["code"],
            }
        dedupe_key = f"reading:{turn['id']}:{plate_row['code']}"
        payload = {"code": code, "turn_id": turn["id"], "plate_code": plate_row["code"]}
        try:
            with conn.transaction():
                job = enqueue(conn, "simulate_classroom_cue", payload, dedupe_key)
        except UniqueViolation:
            queued = conn.execute(
                "SELECT id,kind,status FROM jobs WHERE dedupe_key=%s", (dedupe_key,),
            ).fetchone()
            return {
                "job_id": queued["id"],
                "status": queued["status"],
                "turn_id": turn["id"],
                "plate_code": plate_row["code"],
                "deduplicated": True,
            }
        return {
            "job_id": job["id"],
            "status": job["status"],
            "turn_id": turn["id"],
            "plate_code": plate_row["code"],
        }


@router.get("/{code}/reading")
def report(code: str, plate_code: str | None = None, turn_id: int | None = None,
           _user=Depends(allow())):
    with transaction() as conn:
        target_turn = turn_id if turn_id is not None else active(conn, code)["id"]
        belongs = conn.execute(
            "SELECT 1 FROM presentation_turns WHERE id=%s AND scene_code=%s",
            (target_turn, code),
        ).fetchone()
        if belongs is None:
            raise DomainError(404, "That layout does not belong to this scene")
        if plate_code is not None:
            # Any issued slip stays directly readable by the exact turn+plate pair,
            # even after the plate is switched and the layout is superseded.
            return reading_for(conn, target_turn, plate_code)
        slips = readings_for_turn(conn, target_turn)
        if not slips:
            raise DomainError(404, "That layout has no visible cue report")
        current = active_plate(conn)["code"]
        preferred = next((row for row in slips if row["plate_code"] == current), slips[-1])
        return {"active_plate": current, "turn_id": target_turn,
                "slips": slips, "latest": preferred}


@router.post("/{code}/witness", status_code=201)
def confirm_visual_order(code: str, form: WitnessForm, user=Depends(allow("admin"))):
    with transaction() as conn:
        return present(conn, code, form, user["username"])
