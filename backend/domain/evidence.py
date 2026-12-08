from hashlib import sha256
import json

from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.arrangements import active, mounted
from domain.catalog import scene
from domain.classifier import CONFIDENCE_THRESHOLD, classify
from domain.covers import occlusions
from domain.plates import examples_for, plate


def reading_for(conn, identifier, plate_code):
    row = conn.execute(
        "SELECT * FROM cue_readings WHERE turn_id=%s AND plate_code=%s",
        (identifier, plate_code),
    ).fetchone()
    if row is None:
        raise DomainError(404, "Cue report for that layout and plate version not found")
    return row


def readings_for_turn(conn, identifier):
    return conn.execute(
        "SELECT * FROM cue_readings WHERE turn_id=%s ORDER BY plate_code", (identifier,),
    ).fetchall()


def score(conn, code, identifier, plate_code):
    item = scene(conn, code, lock=True)
    if active(conn, code)["id"] != identifier:
        raise DomainError(409, "Flags changed after the cue check was queued")
    # A queued job keeps the plate version captured at enqueue time; later plate
    # switches never redirect an in-flight reading to another plate.
    sample_plate = plate(conn, plate_code)
    existing = conn.execute(
        "SELECT * FROM cue_readings WHERE turn_id=%s AND plate_code=%s",
        (identifier, plate_code),
    ).fetchone()
    if existing is not None:
        return existing
    marks = mounted(conn, identifier)
    reference = examples_for(conn, plate_code)
    version_fingerprint = sample_plate["sample_fingerprint"]
    cue, probability = classify(reference, marks, plate_code, version_fingerprint)
    collisions = occlusions(marks)
    valid = cue == item["goal_cue"] and probability >= CONFIDENCE_THRESHOLD and not collisions
    digest = sha256(
        json.dumps([plate_code, version_fingerprint, marks], sort_keys=True, default=str).encode()
    ).hexdigest()
    return conn.execute(
        """INSERT INTO cue_readings
              (turn_id,plate_code,inferred_cue,cue_probability,"overlaps",disposition,recipe_digest)
           VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (identifier, plate_code, cue, probability, Jsonb(collisions),
         "awaiting_witness" if valid else "reposition", digest),
    ).fetchone()
