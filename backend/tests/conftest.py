import os
import pathlib

# Where the SQLite test database file lives.
#
# Beside this file by default, which is what you want when running pytest directly.
# Inside Docker the compose `test` service sets TEST_DB_DIR=/tmp, because `./backend` is
# bind-mounted from the host and on Docker Desktop for Windows that mount is a network
# filesystem. SQLite does a lot of small writes and locking, and over that mount it
# intermittently fails outright:
#
#   sqlite3.OperationalError: disk I/O error
#   [SQL: CREATE TABLE notifications (...)]
#
# That is not a test result, but it reads exactly like one in a 10-minute run, and a
# deploy gate nobody trusts is not a gate. A container-local path removes the mount from
# the picture entirely; the file is thrown away with the container either way.
_DB_DIR = pathlib.Path(os.environ.get("TEST_DB_DIR") or pathlib.Path(__file__).parent)
_DB = _DB_DIR / "_test.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_DB.as_posix()}"
os.environ["ENVIRONMENT"] = "test"
# Most tests sign in as the seeded admins, who have not enrolled a second factor, and
# exercise admin features rather than MFA. With MFA required every one of them would
# be confined to the enrolment screens. The tests that are about MFA switch it back on
# (test_security.py::TestMfaEnforcement), and production refuses to start with it off.
os.environ["ADMIN_MFA_REQUIRED"] = "false"


class QueryCounter:
    """Counts statements on the sync engine underneath the async one.

    Shared because more than one suite asserts on round trips rather than only on
    results: the admin overview rewrite was about query count, and
    `commission_for` is on the booking path, where an accidental query per call is the
    kind of regression nothing else would notice.

    `app.db` is imported lazily so this module can be imported before the environment
    above has taken effect.
    """

    def __init__(self) -> None:
        self.count = 0
        self.statements: list[str] = []

    def __enter__(self):
        from sqlalchemy import event

        from app.db import engine

        event.listen(engine.sync_engine, "before_cursor_execute", self._record)
        return self

    def __exit__(self, *_exc):
        from sqlalchemy import event

        from app.db import engine

        event.remove(engine.sync_engine, "before_cursor_execute", self._record)
        return False

    def _record(self, _conn, _cursor, statement, *_rest):
        # Ignore the transaction bookkeeping; only real statements matter here.
        if statement.strip().upper().startswith(("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT")):
            return
        self.count += 1
        self.statements.append(" ".join(statement.split())[:120])
