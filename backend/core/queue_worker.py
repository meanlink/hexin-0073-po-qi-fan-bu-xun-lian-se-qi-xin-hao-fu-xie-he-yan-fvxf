import logging
import signal
import threading
import time

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from core.config import DATABASE_URL
from core.errors import DomainError
from core.readiness import heartbeat
from domain.tasks import run

log = logging.getLogger(__name__)
stop = threading.Event()


def publish_heartbeat():
    while not stop.is_set():
        try:
            heartbeat()
        except Exception:
            log.exception("Cannot update heartbeat")
        stop.wait(3)


def connect():
    # Persistent connection reused across polls; reconnect is handled in the main loop.
    return psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=5, autocommit=True)


def perform_one(conn) -> bool:
    with conn.transaction():
        job = conn.execute(
            "SELECT id, kind, payload FROM jobs WHERE status='queued' "
            "ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED"
        ).fetchone()
        if job is None:
            return False
        try:
            result = Jsonb(run(conn, job["kind"], job["payload"]))
            conn.execute(
                "UPDATE jobs SET status='succeeded', result=%s, completed_at=now() WHERE id=%s",
                (result, job["id"]),
            )
        except DomainError as exc:
            conn.execute(
                "UPDATE jobs SET status='failed', error=%s, completed_at=now() WHERE id=%s",
                (exc.detail, job["id"]),
            )
        except Exception:
            log.exception("Job %s failed", job["id"])
            conn.execute(
                "UPDATE jobs SET status='failed', error='Internal calculation error', "
                "completed_at=now() WHERE id=%s",
                (job["id"],),
            )
        return True


def main():
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    logging.basicConfig(level=logging.INFO)
    conn = connect()
    conn.execute("SELECT 1 FROM jobs LIMIT 1")
    threading.Thread(target=publish_heartbeat, daemon=True).start()
    while not stop.is_set():
        try:
            if not perform_one(conn):
                # Small idle pickup delay keeps submit-to-readback latency under 1s.
                stop.wait(0.05)
        except psycopg.OperationalError:
            log.exception("Database connection lost; reconnecting")
            try:
                conn.close()
            except Exception:
                pass
            for attempt in range(10):
                if stop.is_set():
                    break
                try:
                    conn = connect()
                    break
                except psycopg.OperationalError:
                    stop.wait(0.5 * (attempt + 1))
        except Exception:
            log.exception("Worker could not transact")
            stop.wait(1)


if __name__ == "__main__":
    main()
