"""One-time SQLite legacy profile snapshot; production uses migration 032."""
from sqlalchemy import inspect


def ensure_sqlite_guest_profiles(engine):
    if engine.dialect.name != 'sqlite':
        return
    with engine.begin() as tx:
        inspector = inspect(tx)
        if 'px_event_guests' not in inspector.get_table_names():
            return
        columns = {column['name'] for column in inspector.get_columns('px_event_guests')}
        for field, length in (('name', 160), ('job_title', 160), ('organization', 200)):
            if field in columns:
                continue
            tx.exec_driver_sql(f"ALTER TABLE px_event_guests ADD COLUMN {field} VARCHAR({length}) NOT NULL DEFAULT ''")
            # Only values surviving in the legacy identity can be recovered.
            # Never repeat this backfill: empty snapshots are intentional too.
            tx.exec_driver_sql(f"UPDATE px_event_guests SET {field} = COALESCE((SELECT {field} FROM px_guests WHERE px_guests.id = px_event_guests.guest_id), '')")
