from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.errors import DomainError

Cue = Literal["entry", "pause", "circle"]


class SceneForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    code: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,23}$")
    deck_code: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,23}$")
    goal_cue: Cue


def deck(conn, code):
    fixture = conn.execute("SELECT * FROM flag_decks WHERE code=%s", (code,)).fetchone()
    if fixture is None:
        raise DomainError(404, "Training flag deck not found")
    return fixture


def cards(conn, code):
    return conn.execute(
        "SELECT * FROM practice_flags WHERE deck_code=%s ORDER BY code", (code,),
    ).fetchall()


def scene(conn, code, lock=False):
    query = "SELECT * FROM flag_presentations WHERE code=%s"
    row = conn.execute(query + (" FOR UPDATE" if lock else ""), (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Training flag presentation not found")
    return row


def register(conn, form):
    deck(conn, form.deck_code)
    return conn.execute(
        """INSERT INTO flag_presentations (code,deck_code,goal_cue)
           VALUES (%(code)s,%(deck_code)s,%(goal_cue)s) RETURNING *""", form.model_dump(),
    ).fetchone()
