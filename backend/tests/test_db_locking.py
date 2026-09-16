"""
Database serialisation tests (F0).

The defect: main.py created app.state.db_lock for the REST routes while
IngestService created a separate private lock for writes. Two distinct locks
guarding one SQLite connection exclude nobody, so a read could overlap a write
on a connection opened check_same_thread=False - which db.get_connection's own
comment describes as safe only under external serialisation.

It was reachable, not theoretical. The REST routes are `def`, not `async def`,
so Starlette runs them in a threadpool thread while ingest runs on the event
loop thread. Single-user load made overlap unlikely, which is why it never
surfaced; a dashboard polling several endpoints would change that.

Testing "a race does not happen" directly is unreliable - a passing run proves
only that the interleaving did not occur that time. So these tests assert the
*structural* property that makes the race impossible (one lock object, shared)
plus a contention check that fails loudly if the lock is not actually held
across the write.
"""

import asyncio
import threading

from fastapi.testclient import TestClient

from backend.app.ingest.service import IngestService
from backend.app.models import db
from backend.tests.conftest import make_frame


def new_conn():
    conn = db.get_connection(":memory:")
    db.init_db(conn)
    return conn


def test_ingest_service_uses_the_lock_it_is_given():
    """The wiring invariant, stated as an assertion rather than a comment.
    This is the single check that would have caught the original defect."""
    shared = threading.Lock()
    svc = IngestService(new_conn(), lock=shared)
    assert svc.lock is shared


def test_ingest_service_creates_its_own_lock_only_when_none_is_supplied():
    """Standalone instances (every unit test builds one) have nothing to race
    against, so the parameter stays optional - but the fallback must be a real
    lock, not None."""
    svc = IngestService(new_conn())
    assert isinstance(svc.lock, type(threading.Lock()))


def test_application_wires_one_lock_for_both_reads_and_writes(tmp_path, monkeypatch):
    """
    End-to-end version of the same invariant, against the real app wiring
    rather than a hand-built service. Reads go through app.state.db_lock in
    api/telemetry.py; writes go through IngestService's lock. They must be the
    same object.

    Uses an on-disk database for the same reason test_api.py does: lifespan
    opens the connection on a different thread than the test body, and an
    in-memory SQLite database is visible only to its creating connection.
    """
    import importlib

    monkeypatch.setenv("POWERBARTER_REPLAY", "0")
    monkeypatch.setenv("POWERBARTER_DB", str(tmp_path / "lock.db"))
    from backend.app import main as main_module
    importlib.reload(main_module)

    with TestClient(main_module.app):
        state = main_module.app.state
        assert state.ingest.lock is state.db_lock


def test_lock_is_held_for_the_whole_write_not_just_part_of_it():
    """
    Contention check. A second thread tries to take the same lock while an
    ingest is in flight; it must not succeed until the write completes.

    The write is stretched artificially by wrapping the connection so its
    execute() sleeps - without that, the critical section is far too short to
    observe reliably, and the test would pass whether or not the lock was
    doing anything. Here, failure to hold the lock across the write makes the
    probe acquire immediately and the assertion fail deterministically.
    """
    conn = new_conn()
    shared = threading.Lock()

    acquired_during_write = threading.Event()
    write_in_progress = threading.Event()

    class SlowConn:
        """Delegates everything, but pauses inside the first insert so the
        probe thread has a window in which to attempt acquisition."""

        def __init__(self, inner):
            self._inner = inner

        def execute(self, sql, *args, **kwargs):
            if "INSERT INTO telemetry_raw" in sql:
                write_in_progress.set()
                threading.Event().wait(0.2)
            return self._inner.execute(sql, *args, **kwargs)

        def __getattr__(self, name):
            return getattr(self._inner, name)

    svc = IngestService(SlowConn(conn), lock=shared)

    def probe():
        write_in_progress.wait(timeout=2)
        if shared.acquire(blocking=False):
            acquired_during_write.set()
            shared.release()

    t = threading.Thread(target=probe)
    t.start()
    asyncio.run(svc.ingest_frame(make_frame(node_id=1, seq=0)))
    t.join(timeout=3)

    assert not acquired_during_write.is_set(), (
        "another thread acquired the connection lock while a write was in "
        "progress - the write is not fully serialised"
    )
