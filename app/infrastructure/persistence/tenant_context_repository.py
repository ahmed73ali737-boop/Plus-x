from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.infrastructure.persistence.tenant_context_tables import contexts


class SqlTenantContext:
    def get(self, tx, user_id):
        row = tx.execute(select(contexts).where(contexts.c.user_id == user_id)).mappings().first()
        return dict(row) if row else None

    def save(self, tx, user_id, expected, values):
        if expected == 0:
            factory = pg_insert if tx.dialect.name == 'postgresql' else sqlite_insert
            return tx.execute(factory(contexts).values(user_id=user_id, revision=1, **values).
                on_conflict_do_nothing(index_elements=['user_id']).returning(contexts.c.revision)).scalar_one_or_none() is not None
        return tx.execute(update(contexts).where(contexts.c.user_id == user_id, contexts.c.revision == expected).
            values(revision=expected + 1, **values).returning(contexts.c.revision)).scalar_one_or_none() is not None
