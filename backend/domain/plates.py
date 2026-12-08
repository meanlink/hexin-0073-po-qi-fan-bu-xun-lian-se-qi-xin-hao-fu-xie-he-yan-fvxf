from hashlib import sha256
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from psycopg.types.json import Jsonb

from core.errors import DomainError

Cue = Literal["entry", "pause", "circle"]
STARTER_PLATE = "PLATE-STARTER"

# Plates are immutable, so reference rows load once per process per plate.
_REFERENCE_CACHE: dict[str, list] = {}
_CACHE_LIMIT = 32


class ExampleMark(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    hue: str = Field(pattern=r"^(amber|turquoise|ivory|plum)$")
    emblem: str = Field(pattern=r"^(stripe|dot|diamond|wave)$")


class PlateExample(BaseModel):
    ref: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{1,31}$")
    cue: Cue
    ordered_marks: list[ExampleMark] = Field(min_length=2, max_length=6)


class PlateForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    code: str = Field(pattern=r"^[A-Z][A-Z0-9-]{3,23}$")
    label: str = Field(min_length=2, max_length=80)
    examples: list[PlateExample] = Field(min_length=9, max_length=12000)


def plate(conn, code, lock=False):
    row = conn.execute(
        "SELECT * FROM cue_plates WHERE code=%s" + (" FOR UPDATE" if lock else ""), (code,),
    ).fetchone()
    if row is None:
        raise DomainError(404, "Cue sample plate not found")
    if row["sample_fingerprint"] is None:
        # Backfill for plates created before fingerprints were persisted.
        reference = conn.execute(
            "SELECT ref,cue,ordered_marks FROM cue_examples WHERE plate_code=%s ORDER BY ref",
            (code,),
        ).fetchall()
        digest = fingerprint([dict(item) for item in reference])
        conn.execute(
            "UPDATE cue_plates SET sample_fingerprint=%s WHERE code=%s", (digest, code),
        )
        row = {**row, "sample_fingerprint": digest}
        _REFERENCE_CACHE[code] = reference
    return row


def active_plate(conn, lock=False):
    row = conn.execute(
        "SELECT * FROM cue_plates WHERE active" + (" FOR UPDATE" if lock else ""),
    ).fetchone()
    if row is None:
        raise DomainError(409, "No active cue sample plate")
    return row


def fingerprint(references):
    return sha256(
        json.dumps(references, sort_keys=True, default=str).encode()
    ).hexdigest()


def examples_for(conn, plate_code):
    cached = _REFERENCE_CACHE.get(plate_code)
    if cached is not None:
        return cached
    rows = conn.execute(
        "SELECT ref,cue,ordered_marks FROM cue_examples WHERE plate_code=%s ORDER BY ref",
        (plate_code,),
    ).fetchall()
    if len(_REFERENCE_CACHE) >= _CACHE_LIMIT:
        _REFERENCE_CACHE.pop(next(iter(_REFERENCE_CACHE)))
    _REFERENCE_CACHE[plate_code] = rows
    return rows


def _validate(form):
    refs = [item.ref for item in form.examples]
    if len(set(refs)) != len(refs):
        raise DomainError(409, "Sample references inside a plate must be distinct")
    by_cue = {cue: 0 for cue in ("entry", "pause", "circle")}
    for item in form.examples:
        by_cue[item.cue] += 1
    sparse = [cue for cue, count in by_cue.items() if count < 3]
    if sparse:
        raise DomainError(409, f"Plate needs at least three examples for each cue; missing: {', '.join(sparse)}")
    return [(item.ref, item.cue, item.model_dump()["ordered_marks"]) for item in form.examples]


def register(conn, form, actor):
    if conn.execute("SELECT 1 FROM cue_plates WHERE code=%s", (form.code,)).fetchone():
        raise DomainError(409, "Cue sample plate code already exists")
    rows = _validate(form)
    reference_payload = [
        {"ref": ref, "cue": cue, "ordered_marks": marks} for ref, cue, marks in rows
    ]
    conn.execute(
        "INSERT INTO cue_plates (code,label,active,sample_fingerprint,created_by) "
        "VALUES (%s,%s,false,%s,%s)",
        (form.code, form.label, fingerprint(reference_payload), actor),
    )
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO cue_examples (ref,cue,ordered_marks,plate_code) VALUES (%s,%s,%s,%s)",
            [(ref, cue, Jsonb(marks), form.code) for ref, cue, marks in rows],
        )
    return plate(conn, form.code)


def activate(conn, code, actor):
    # Single transaction: any failure rolls back and leaves the previous plate active.
    target = plate(conn, code, lock=True)
    conn.execute("UPDATE cue_plates SET active=false WHERE active")
    conn.execute("UPDATE cue_plates SET active=true WHERE code=%s", (code,))
    conn.execute(
        "INSERT INTO plate_activations (plate_code,activated_by) VALUES (%s,%s)",
        (code, actor),
    )
    return target


def catalogue(conn):
    items = conn.execute(
        """SELECT p.*,(SELECT count(*) FROM cue_examples e WHERE e.plate_code=p.code) AS example_count
           FROM cue_plates p ORDER BY p.created_at, p.code""",
    ).fetchall()
    return items
