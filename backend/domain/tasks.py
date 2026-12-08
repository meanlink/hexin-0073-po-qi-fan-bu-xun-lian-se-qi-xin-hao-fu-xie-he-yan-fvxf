from fastapi.encoders import jsonable_encoder
from core.errors import DomainError
from domain.evidence import score


def run(conn, kind, payload):
    if kind != "simulate_classroom_cue":
        raise DomainError(400, "Worker action is unavailable")
    return jsonable_encoder(
        score(conn, payload["code"], payload["turn_id"], payload["plate_code"])
    )
