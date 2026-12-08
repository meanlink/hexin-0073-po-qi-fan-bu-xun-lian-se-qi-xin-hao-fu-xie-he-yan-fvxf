"""Rollback and concurrency checks for cue plate switching."""
import os
import sys
import time
import urllib.error
import urllib.request
import json

import psycopg

from core.config import DATABASE_URL

BASE = os.environ.get("VERIFY_BASE", "http://127.0.0.1:18080")
FAILURES = []


def check(name, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name}{(' - ' + detail) if detail else ''}")
    if not ok:
        FAILURES.append(name)


def call(method, path, token, body=None, expect=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read() or b"null")
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            payload = json.loads(raw or b"null")
        except json.JSONDecodeError:
            payload = {"detail": raw.decode(errors="replace")[:200]}
        if expect is not None and exc.code != expect:
            raise AssertionError(f"{path} expected {expect} got {exc.code}: {payload}")
        return exc.code, payload


def login(u, p):
    return call("POST", "/auth/login", "", {"username": u, "password": p}, expect=200)[1]["access_token"]


def main():
    admin = login("admin", os.environ.get("DEMO_ADMIN_PASSWORD", "admin-hexin-demo"))
    operator = login("operator", os.environ.get("DEMO_OPERATOR_PASSWORD", "operator-hexin-demo"))

    # 1. Activation inside a transaction that aborts leaves the old plate active.
    with psycopg.connect(DATABASE_URL) as conn:
        before = conn.execute("SELECT code FROM cue_plates WHERE active").fetchone()[0]
        conn.execute(
            "INSERT INTO cue_plates (code,label,active,created_by) VALUES ('PLATE-ROLLBACK','rollback probe',false,'admin')"
        )
        conn.execute("UPDATE cue_plates SET active=false WHERE active")
        conn.execute("UPDATE cue_plates SET active=true WHERE code='PLATE-ROLLBACK'")
        conn.execute("INSERT INTO plate_activations (plate_code,activated_by) VALUES ('PLATE-ROLLBACK','admin')")
        conn.rollback()
        after = conn.execute("SELECT code FROM cue_plates WHERE active").fetchone()[0]
        gone = conn.execute("SELECT 1 FROM cue_plates WHERE code='PLATE-ROLLBACK'").fetchone()
    check("aborted switch leaves previous plate active", before == after, f"{before} -> {after}")
    check("rolled-back plate row does not exist", gone is None)

    # 2. Only one plate can ever be active (partial unique index).
    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute(
            "INSERT INTO cue_plates (code,label,active,created_by) VALUES ('PLATE-DUP','dup probe',false,'admin')"
        )
        try:
            conn.execute("UPDATE cue_plates SET active=true WHERE code='PLATE-DUP'")
            check("second active plate rejected", False)
        except psycopg.errors.UniqueViolation:
            check("second active plate rejected", True)
        conn.rollback()

    # 3. The dedupe unique index rejects two jobs with the same key. Fully rolled back
    #    with a probe-only key so it cannot poison the real scene used below.
    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute("INSERT INTO jobs (kind,payload,dedupe_key) VALUES "
                     "('simulate_classroom_cue','{}'::jsonb,'reading:probe:PLATE-PROBE')")
        try:
            conn.execute("INSERT INTO jobs (kind,payload,dedupe_key) VALUES "
                         "('simulate_classroom_cue','{}'::jsonb,'reading:probe:PLATE-PROBE')")
            check("duplicate job dedupe key rejected", False)
        except psycopg.errors.UniqueViolation:
            check("duplicate job dedupe key rejected", True)
        conn.rollback()

    # 4. On a clean scene, the HTTP idempotency path never creates a second job/slip.
    #    Before the worker drains it returns the same queued job (deduplicated); once
    #    scored it returns already_scored. Both outcomes collapse onto one record.
    call("POST", "/scenes", admin,
         {"code": "SCENE-DEDUP", "deck_code": "DECK-C26", "goal_cue": "entry"}, expect=201)
    call("POST", "/scenes/SCENE-DEDUP/arrangements", operator,
         {"placements": [{"flag_code": "FLAG-A1", "left_cm": 0, "right_cm": 22},
                         {"flag_code": "FLAG-T1", "left_cm": 25, "right_cm": 48},
                         {"flag_code": "FLAG-A2", "left_cm": 53, "right_cm": 75}]}, expect=201)
    with psycopg.connect(DATABASE_URL) as conn:
        turn = conn.execute(
            "SELECT id FROM presentation_turns WHERE scene_code='SCENE-DEDUP'").fetchone()[0]
        plate = conn.execute("SELECT code FROM cue_plates WHERE active").fetchone()[0]
        key = f"reading:{turn}:{plate}"
    s1, j1 = call("POST", "/scenes/SCENE-DEDUP/reading", operator, expect=202)
    s2, j2 = call("POST", "/scenes/SCENE-DEDUP/reading", operator, expect=202)
    same_queued_job = (
        j1.get("job_id") is not None and j1["job_id"] == j2["job_id"]
        and j2.get("deduplicated") is True
    )
    already_scored = j2.get("status") == "already_scored" and j2.get("job_id") is None
    check("repeat enqueue collapses (deduplicated job or already_scored)",
          same_queued_job or already_scored, f"{j1} vs {j2}")
    # Wait for the single queued job to produce its slip before counting.
    if j1.get("job_id") is not None:
        deadline = time.time() + 15
        with psycopg.connect(DATABASE_URL) as conn:
            while time.time() < deadline:
                done = conn.execute(
                    "SELECT status FROM jobs WHERE id=%s", (j1["job_id"],)).fetchone()[0]
                if done in ("succeeded", "failed"):
                    break
                time.sleep(0.05)
    with psycopg.connect(DATABASE_URL) as conn:
        job_count = conn.execute(
            "SELECT count(*) FROM jobs WHERE dedupe_key=%s", (key,)).fetchone()[0]
        slip_count = conn.execute(
            """SELECT count(*) FROM cue_readings r JOIN presentation_turns t ON t.id=r.turn_id
               WHERE t.scene_code='SCENE-DEDUP' AND r.plate_code=%s""", (plate,)).fetchone()[0]
    check("exactly one job and one slip for the layout+plate",
          job_count == 1 and slip_count == 1, f"jobs={job_count} slips={slip_count}")

    # 5. Plate immutability: examples have no update API; FK blocks deleting a used plate.
    with psycopg.connect(DATABASE_URL) as conn:
        try:
            conn.execute("DELETE FROM cue_plates WHERE code=%s", (plate,))
            check("deleting a referenced plate is blocked", False)
        except psycopg.errors.ForeignKeyViolation:
            check("deleting a referenced plate is blocked", True)
        conn.rollback()

    print("\nSUMMARY:", "ALL PASS" if not FAILURES else f"FAILURES: {FAILURES}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
