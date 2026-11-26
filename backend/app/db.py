"""Opens the SQLite database, with foreign keys on and the event log locked."""

from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, create_engine

from app import models  # noqa: F401  (registers the tables)

LOCK_EVENTS = [
    """CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
       BEGIN SELECT RAISE(ABORT, 'events cannot be changed'); END""",
    """CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
       BEGIN SELECT RAISE(ABORT, 'events cannot be deleted'); END""",
]


def add_missing_columns(engine: Engine) -> list[str]:
    """A database made by an older version lacks columns added since. create_all() makes missing tables,
    never missing columns, so add them here (bug B35). Each gets its default, or empty."""
    added = []
    with engine.begin() as conn:
        for table in SQLModel.metadata.sorted_tables:
            have = {row[1] for row in conn.execute(text(f'PRAGMA table_info("{table.name}")'))}
            for col in table.columns:
                if col.name in have:
                    continue
                default = col.default.arg if col.default is not None and not callable(col.default.arg) else None
                kind = col.type.compile(dialect=engine.dialect)
                if isinstance(default, bool):
                    default = int(default)
                literal = "" if default is None else f" DEFAULT {default!r}" if not isinstance(default, str) else " DEFAULT '" + default.replace("'", "''") + "'"
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {kind}{literal}'))
                added.append(f"{table.name}.{col.name}")
    return added


def open_db(url: str = "sqlite://") -> Engine:
    memory = url in {"sqlite://", "sqlite:///:memory:"}
    engine = create_engine(url, **({"poolclass": StaticPool, "connect_args": {"check_same_thread": False}} if memory else {}))

    @event.listens_for(engine, "connect")
    def _foreign_keys_on(conn, _record):
        conn.execute("PRAGMA foreign_keys=ON")

    SQLModel.metadata.create_all(engine)
    add_missing_columns(engine)
    with engine.begin() as conn:
        for sql in LOCK_EVENTS:
            conn.execute(text(sql))
    return engine
