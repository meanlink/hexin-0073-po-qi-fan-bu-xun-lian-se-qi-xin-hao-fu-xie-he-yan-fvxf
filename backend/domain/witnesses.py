from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.arrangements import active, mounted
from domain.catalog import scene
from domain.evidence import readings_for_turn
from domain.plates import active_plate


class WitnessForm(BaseModel):
    turn_id: int = Field(gt=0)
    read_flags: list[str] = Field(min_length=2, max_length=6)


def present(conn, code, form, actor):
    scene(conn, code, lock=True)
    current = active(conn, code)
    if current["id"] != form.turn_id:
        raise DomainError(409, "Only the newest visible arrangement can be witnessed")
    plate_code = active_plate(conn)["code"]
    slip = next(
        (row for row in readings_for_turn(conn, current["id"]) if row["plate_code"] == plate_code),
        None,
    )
    if slip is None:
        raise DomainError(409, "Run a cue reading on the active sample plate before witnessing")
    if slip["disposition"] != "awaiting_witness":
        raise DomainError(409, "Occluded or mismatched flag presentations must be rearranged")
    if form.read_flags != [flag["flag_code"] for flag in mounted(conn, current["id"])]:
        raise DomainError(409, "Witnessed face order must match the independently read flag sequence")
    return conn.execute(
        """INSERT INTO witnessed_views (turn_id,plate_code,read_flags,teacher)
           VALUES (%s,%s,%s,%s) RETURNING *""",
        (current["id"], plate_code, Jsonb(form.read_flags), actor),
    ).fetchone()


def catalogue(conn, code):
    item = scene(conn, code)
    turns = conn.execute(
        "SELECT * FROM presentation_turns WHERE scene_code=%s ORDER BY revision", (code,),
    ).fetchall()
    history = []
    for turn in turns:
        readings = conn.execute(
            """SELECT r.plate_code,r.inferred_cue,r.cue_probability,r.disposition,r.recipe_digest
               FROM cue_readings r WHERE r.turn_id=%s ORDER BY r.plate_code""",
            (turn["id"],),
        ).fetchall()
        witness = conn.execute(
            "SELECT plate_code,read_flags,teacher FROM witnessed_views WHERE turn_id=%s",
            (turn["id"],),
        ).fetchone()
        history.append({**turn, "readings": readings, "witness": witness})
    return {**item, "turns": history}
