import os
import pathlib

_DB = pathlib.Path(__file__).parent / "_test.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_DB.as_posix()}"
os.environ["ENVIRONMENT"] = "test"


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
