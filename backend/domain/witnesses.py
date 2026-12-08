from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.arrangements import active, mounted
from domain.catalog import scene
from domain.evidence import reading


class WitnessForm(BaseModel):
    turn_id: int = Field(gt=0)
    read_flags: list[str] = Field(min_length=2, max_length=6)


def present(conn, code, form, actor):
    scene(conn, code, lock=True)
    current = active(conn, code)
    if current["id"] != form.turn_id:
        raise DomainError(409, "Only the newest visible arrangement can be witnessed")
    if reading(conn, current["id"])["disposition"] != "awaiting_witness":
        raise DomainError(409, "Occluded or mismatched flag presentations must be rearranged")
    if form.read_flags != [flag["flag_code"] for flag in mounted(conn, current["id"])]:
        raise DomainError(409, "Witnessed face order must match the independently read flag sequence")
    return conn.execute(
        "INSERT INTO witnessed_views (turn_id,read_flags,teacher) VALUES (%s,%s,%s) RETURNING *",
        (current["id"], Jsonb(form.read_flags), actor),
    ).fetchone()


def catalogue(conn, code):
    item = scene(conn, code)
    turns = conn.execute(
        """SELECT t.*,c.disposition,c.inferred_cue,r.teacher,r.read_flags FROM presentation_turns t
           LEFT JOIN cue_readings c ON c.turn_id=t.id LEFT JOIN witnessed_views r ON r.turn_id=t.id
           WHERE t.scene_code=%s ORDER BY t.revision""", (code,),
    ).fetchall()
    return {**item, "turns": turns}
