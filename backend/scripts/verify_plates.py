"""End-to-end verification for cue-plate versioning rules.

Expects the API on VERIFY_BASE and a queue worker whose pid is in /tmp/worker.pid.
Run:
  DATABASE_URL=... REDIS_URL=... PROJECT_ID=... JWT_SECRET=... \
      PYTHONPATH=. python3 scripts/verify_plates.py
"""
import json
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request

import psycopg

from core.config import DATABASE_URL

BASE = os.environ.get("VERIFY_BASE", "http://127.0.0.1:18080")
WORKER_LOG = "/tmp/verify-worker.log"
FAILURES = []


def check(name, condition, detail=""):
    print(f"[{'PASS' if condition else 'FAIL'}] {name}{(' - ' + detail) if detail else ''}")
    if not condition:
        FAILURES.append(name)


def call(method, path, token=None, body=None, expect=None):
    data = json.dumps(body).encode() if body is not None else None
    last_error = None
    for attempt in range(20):
        req = urllib.request.Request(BASE + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw = resp.read()
                payload = json.loads(raw or b"null")
                status = resp.status
            break
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                payload = json.loads(raw or b"null")
            except json.JSONDecodeError:
                payload = {"detail": raw.decode(errors="replace")[:200]}
            status = exc.code
            break
        except (urllib.error.URLError, ConnectionError) as exc:
            last_error = exc
            time.sleep(0.25)
    else:
        raise AssertionError(f"{method} {path} never connected: {last_error}")
    if expect is not None and status != expect:
        raise AssertionError(f"{method} {path} expected {expect} got {status}: {payload}")
    return status, payload


def login(username, password):
    _, payload = call("POST", "/auth/login", body={"username": username, "password": password}, expect=200)
    return payload["access_token"]


def wait_job(token, job_id, timeout_s=30):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        _, job = call("GET", f"/jobs/{job_id}", token)
        if job["status"] in ("succeeded", "failed"):
            return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not finish")


def wait_readable(turn_id, plate_code, timeout_s=5.0):
    deadline = time.time() + timeout_s
    with psycopg.connect(DATABASE_URL) as conn:
        while time.time() < deadline:
            row = conn.execute(
                "SELECT 1 FROM cue_readings WHERE turn_id=%s AND plate_code=%s",
                (turn_id, plate_code),
            ).fetchone()
            if row is not None:
                return True
            time.sleep(0.02)
    return False


def arrange(token, code, spans):
    placements = [
        {"flag_code": flag, "left_cm": left, "right_cm": right}
        for flag, left, right in spans
    ]
    _, turn = call("POST", f"/scenes/{code}/arrangements", token,
                   {"placements": placements}, expect=201)
    return turn


def control_worker():
    pidfile = "/tmp/worker.pid"
    pid = int(open(pidfile).read().strip()) if os.path.exists(pidfile) else None

    def stop():
        if pid is None:
            return
        os.kill(pid, signal.SIGTERM)
        for _ in range(100):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            time.sleep(0.02)

    def start():
        env = dict(os.environ)
        env.setdefault("PYTHONPATH", os.getcwd())
        log = open(WORKER_LOG, "a")
        proc = subprocess.Popen(
            [sys.executable, "-m", "core.queue_worker"],
            cwd=os.getcwd(), env=env, stdout=log, stderr=log,
            start_new_session=True,
        )
        deadline = time.time() + 10
        with psycopg.connect(DATABASE_URL) as conn:
            while time.time() < deadline:
                try:
                    conn.execute("SELECT 1")
                    return proc
                except psycopg.Error:
                    time.sleep(0.1)
        return proc

    return stop, start


def main():
    admin = login("admin", os.environ.get("DEMO_ADMIN_PASSWORD", "admin-hexin-demo"))
    operator = login("operator", os.environ.get("DEMO_OPERATOR_PASSWORD", "operator-hexin-demo"))
    viewer = login("viewer", os.environ.get("DEMO_VIEWER_PASSWORD", "viewer-hexin-demo"))
    stop_worker, start_worker = control_worker()

    # 1. Exactly one active starter plate; references carry the version.
    _, plates = call("GET", "/cue-plates", viewer)
    check("one active starter plate",
          plates["active"]["code"] == "PLATE-STARTER"
          and sum(1 for p in plates["plates"] if p["active"]) == 1)
    _, refs = call("GET", "/teaching-cues", viewer)
    check("teaching references expose plate version",
          refs["plate_code"] == "PLATE-STARTER" and len(refs["examples"]) == 12)

    # 2. Role and validation guards.
    status, _ = call("POST", "/cue-plates", viewer,
                     {"code": "PLATE-X", "label": "No permission", "examples": []})
    check("viewer cannot create plate", status == 403)
    thin = [{"ref": f"R{i}", "cue": "entry",
             "ordered_marks": [{"hue": "amber", "emblem": "stripe"},
                               {"hue": "turquoise", "emblem": "dot"}]} for i in range(9)]
    status, msg = call("POST", "/cue-plates", admin,
                       {"code": "PLATE-THIN", "label": "Thin plate", "examples": thin})
    check("plate needs 3+ examples per cue", status == 409 and "missing" in msg["detail"])

    # 3. New scene + arrangement + first reading on the starter plate.
    scene_code = "SCENE-VERIFY"
    call("POST", "/scenes", admin,
         {"code": scene_code, "deck_code": "DECK-C26", "goal_cue": "entry"}, expect=201)
    turn1 = arrange(operator, scene_code,
                    [("FLAG-A1", 0, 22), ("FLAG-T1", 25, 48), ("FLAG-A2", 53, 75)])
    _, queued = call("POST", f"/scenes/{scene_code}/reading", operator, expect=202)
    check("enqueue pins plate version", queued["plate_code"] == "PLATE-STARTER")
    job = wait_job(operator, queued["job_id"])
    check("reading job succeeded", job["status"] == "succeeded", job.get("error", ""))
    first_slip = job["result"]
    check("slip records used plate",
          first_slip["plate_code"] == "PLATE-STARTER"
          and first_slip["inferred_cue"] == "entry"
          and first_slip["cue_probability"] >= 0.75)

    # 4. Idempotent rerun: no new record, no new job, identical class/confidence.
    with psycopg.connect(DATABASE_URL) as conn:
        before = conn.execute(
            "SELECT count(*) FROM cue_readings WHERE turn_id=%s", (turn1["id"],)).fetchone()[0]
        jobs_before = conn.execute("SELECT count(*) FROM jobs").fetchone()[0]
        stored = conn.execute(
            "SELECT inferred_cue,cue_probability FROM cue_readings "
            "WHERE turn_id=%s AND plate_code=%s",
            (turn1["id"], "PLATE-STARTER")).fetchone()
    _, again = call("POST", f"/scenes/{scene_code}/reading", operator, expect=202)
    check("rerun returns already_scored without job",
          again["status"] == "already_scored" and again["job_id"] is None)
    with psycopg.connect(DATABASE_URL) as conn:
        after = conn.execute(
            "SELECT count(*) FROM cue_readings WHERE turn_id=%s", (turn1["id"],)).fetchone()[0]
        jobs_after = conn.execute("SELECT count(*) FROM jobs").fetchone()[0]
    check("rerun adds no reading record", before == after == 1)
    check("rerun adds no job record", jobs_before == jobs_after)
    check("class and confidence unchanged",
          stored[0] == first_slip["inferred_cue"]
          and abs(float(stored[1]) - float(first_slip["cue_probability"])) < 1e-12)

    # 5. The issued slip stays readable by version after later plate switches.
    _, report = call("GET", f"/scenes/{scene_code}/reading?plate_code=PLATE-STARTER", viewer)
    check("old slip still readable with original basis",
          report["recipe_digest"] == first_slip["recipe_digest"]
          and report["plate_code"] == "PLATE-STARTER")

    # 6. Create a different plate; it is inactive until explicitly switched.
    call("POST", "/cue-plates", admin,
         {"code": "PLATE-V2", "label": "Plum dominated retraining table",
          "examples": build_plum_plate()}, expect=201)
    _, inactive = call("GET", "/cue-plates", viewer)
    check("new plate starts inactive",
          next(p for p in inactive["plates"] if p["code"] == "PLATE-V2")["active"] is False)

    # 7. Pinning: with the worker stopped, a queued job survives a plate switch and
    #    still runs against the plate captured at enqueue time.
    stop_worker()
    try:
        turn2 = arrange(operator, scene_code,
                        [("FLAG-A1", 0, 20), ("FLAG-T1", 24, 46), ("FLAG-A2", 52, 74)])
        _, pinned = call("POST", f"/scenes/{scene_code}/reading", operator, expect=202)
        check("second turn queued on starter", pinned["plate_code"] == "PLATE-STARTER")
        time.sleep(0.3)
        with psycopg.connect(DATABASE_URL) as conn:
            state = conn.execute("SELECT status FROM jobs WHERE id=%s",
                                 (pinned["job_id"],)).fetchone()[0]
        check("job stays queued while worker is stopped", state == "queued")
        call("POST", "/cue-plates/PLATE-V2/activate", admin, expect=200)
        _, mid = call("GET", "/cue-plates", viewer)
        check("switch made PLATE-V2 active while job still queued",
              mid["active"]["code"] == "PLATE-V2")
    finally:
        start_worker()
    job2 = wait_job(operator, pinned["job_id"])
    check("queued job kept starter plate mid-flight",
          job2["status"] == "succeeded" and job2["result"]["plate_code"] == "PLATE-STARTER",
          job2.get("error", ""))

    # 8. A failed activation leaves the current plate untouched.
    status, _ = call("POST", "/cue-plates/PLATE-MISSING/activate", admin)
    check("unknown plate activation rejected", status == 404)
    _, plates_now = call("GET", "/cue-plates", viewer)
    check("failed switch preserves active plate", plates_now["active"]["code"] == "PLATE-V2")

    # 9. A post-switch reading recomputes against the whole new plate as a separate slip.
    _, queued_v2 = call("POST", f"/scenes/{scene_code}/reading", operator, expect=202)
    check("post-switch reading uses new plate", queued_v2["plate_code"] == "PLATE-V2")
    slip_v2 = wait_job(operator, queued_v2["job_id"])["result"]
    check("new slip issued separately (not overwritten)",
          slip_v2["plate_code"] == "PLATE-V2"
          and slip_v2["recipe_digest"] != first_slip["recipe_digest"]
          and slip_v2["turn_id"] != first_slip["turn_id"])
    _, both = call("GET", f"/scenes/{scene_code}/reading", viewer)
    check("slip index keeps both versions",
          sorted(s["plate_code"] for s in both["slips"]) == ["PLATE-STARTER", "PLATE-V2"]
          and both["active_plate"] == "PLATE-V2")

    # 10. Course history separates the readings by plate.
    _, history = call("GET", f"/scenes/{scene_code}", viewer)
    plates_seen = {r["plate_code"] for t in history["turns"] for r in t["readings"]}
    check("history distinguishes readings by plate",
          {"PLATE-STARTER", "PLATE-V2"} <= plates_seen, str(sorted(plates_seen)))

    # 11. Witness only accepts the active plate's awaiting slip; version is recorded.
    call("POST", "/scenes", admin,
         {"code": "SCENE-WIT", "deck_code": "DECK-C26", "goal_cue": "pause"}, expect=201)
    turn_blocked = arrange(operator, "SCENE-WIT",
                           [("FLAG-P1", 0, 32), ("FLAG-P2", 24, 52), ("FLAG-I1", 55, 82)])
    _, jb = call("POST", "/scenes/SCENE-WIT/reading", operator, expect=202)
    slip_blocked = wait_job(operator, jb["job_id"])["result"]
    check("overlapping layout is reposition on active plate",
          slip_blocked["disposition"] == "reposition" and len(slip_blocked["overlaps"]) >= 1)
    status, msg = call("POST", "/scenes/SCENE-WIT/witness", admin,
                       {"turn_id": turn_blocked["id"],
                        "read_flags": ["FLAG-P1", "FLAG-P2", "FLAG-I1"]})
    check("witness blocked when active plate slip is reposition",
          status == 409, msg.get("detail", str(msg)))
    turn3 = arrange(operator, "SCENE-WIT",
                    [("FLAG-P1", 0, 20), ("FLAG-P2", 24, 46), ("FLAG-I1", 52, 74)])
    _, j3 = call("POST", "/scenes/SCENE-WIT/reading", operator, expect=202)
    slip3 = wait_job(operator, j3["job_id"])["result"]
    check("pause layout passes on V2 plate",
          slip3["disposition"] == "awaiting_witness" and slip3["inferred_cue"] == "pause")
    _, witness = call("POST", "/scenes/SCENE-WIT/witness", admin,
                      {"turn_id": turn3["id"],
                       "read_flags": ["FLAG-P1", "FLAG-P2", "FLAG-I1"]}, expect=201)
    check("witness records plate version", witness["plate_code"] == "PLATE-V2")
    status, msg = call("POST", "/scenes/SCENE-WIT/witness", admin,
                       {"turn_id": turn3["id"],
                        "read_flags": ["FLAG-P1", "FLAG-P2", "FLAG-I1"]})
    check("duplicate witness on same plate rejected",
          status == 409, msg.get("detail", str(msg)))

    # 12. Performance: 4800 references, 24 consecutive submit-to-readable cycles <= 1s.
    perf_ok, worst = performance_run(operator, admin, "SCENE-PERF")
    check("24 consecutive readings each <=1000ms with 4800 references",
          perf_ok, f"worst={worst:.1f}ms")

    print("\nSUMMARY:", "ALL PASS" if not FAILURES else f"{len(FAILURES)} FAILURES: {FAILURES}")
    return 1 if FAILURES else 0


def build_plum_plate():
    marks = {
        "pause": [{"hue": "plum", "emblem": "dot"}, {"hue": "plum", "emblem": "wave"}],
        "entry": [{"hue": "amber", "emblem": "stripe"}, {"hue": "turquoise", "emblem": "dot"}],
        "circle": [{"hue": "ivory", "emblem": "wave"}, {"hue": "ivory", "emblem": "diamond"}],
    }
    out = []
    for cue, ordered in marks.items():
        for i in range(1600):
            out.append({"ref": f"V2-{cue.upper()}-{i:04d}", "cue": cue, "ordered_marks": ordered})
    return out


def build_big_plate():
    palettes = {
        "entry": [("amber", "stripe"), ("turquoise", "dot")],
        "pause": [("plum", "dot"), ("plum", "wave")],
        "circle": [("ivory", "wave"), ("ivory", "diamond")],
    }
    out = []
    for cue, pair in palettes.items():
        for i in range(1600):
            out.append({"ref": f"BIG-{cue.upper()}-{i:04d}", "cue": cue,
                        "ordered_marks": [{"hue": pair[0][0], "emblem": pair[0][1]},
                                          {"hue": pair[1][0], "emblem": pair[1][1]}]})
    return out


def performance_run(operator, admin, scene_code):
    call("POST", "/scenes", admin,
         {"code": scene_code, "deck_code": "DECK-C26", "goal_cue": "entry"}, expect=201)
    call("POST", "/cue-plates", admin,
         {"code": "PLATE-BIG4800", "label": "Four thousand eight hundred references",
          "examples": build_big_plate()}, expect=201)
    call("POST", "/cue-plates/PLATE-BIG4800/activate", admin, expect=200)
    spans = [("FLAG-A1", 0, 18), ("FLAG-T1", 22, 44), ("FLAG-A2", 50, 72)]
    worst = 0.0
    for _ in range(24):
        turn = arrange(operator, scene_code, spans)
        start = time.perf_counter()
        _, queued = call("POST", f"/scenes/{scene_code}/reading", operator, expect=202)
        if not wait_readable(turn["id"], "PLATE-BIG4800"):
            return False, (time.perf_counter() - start) * 1000
        elapsed_ms = (time.perf_counter() - start) * 1000
        worst = max(worst, elapsed_ms)
        if elapsed_ms > 1000:
            return False, worst
    return True, worst


if __name__ == "__main__":
    sys.exit(main())
