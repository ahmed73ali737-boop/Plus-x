from sqlalchemy import insert, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.infrastructure.persistence.plan_catalog_tables import plans, versions


class SqlPlanCatalog:
    def published(self, tx, limit, after):
        query = (select(versions.c.plan_code, versions.c.version, versions.c.definition,
                        versions.c.published_at)
                 .join(plans, (plans.c.code == versions.c.plan_code)
                       & (plans.c.published_version == versions.c.version))
                 .where(versions.c.plan_code > after)
                 .order_by(versions.c.plan_code).limit(limit))
        return tx.execute(query).mappings().all()

    def published_for(self, tx, codes):
        query = (select(versions.c.plan_code, versions.c.version, versions.c.definition)
                 .join(plans, (plans.c.code == versions.c.plan_code)
                       & (plans.c.published_version == versions.c.version))
                 .where(versions.c.plan_code.in_(codes)))
        return {row['plan_code']: row for row in tx.execute(query).mappings()}

    def list(self, tx):
        return tx.execute(select(plans).order_by(plans.c.code)).mappings().all()

    def locked(self, tx, code):
        query = select(plans).where(plans.c.code == code).with_for_update()
        return tx.execute(query).mappings().one_or_none()

    def create(self, tx, code, draft):
        factory = postgres_insert if tx.dialect.name == 'postgresql' else sqlite_insert
        statement = factory(plans).values(code=code, revision=1, published_version=0, draft=draft)
        statement = statement.on_conflict_do_nothing(index_elements=[plans.c.code]).returning(plans.c.code)
        return tx.execute(statement).scalar_one_or_none() is not None

    def update(self, tx, code, **changes):
        tx.execute(update(plans).where(plans.c.code == code).values(**changes))

    def by_source(self, tx, code, revision):
        query = select(versions).where(versions.c.plan_code == code, versions.c.source_revision == revision)
        return tx.execute(query).mappings().one_or_none()

    def history(self, tx, code):
        query = select(versions).where(versions.c.plan_code == code).order_by(versions.c.version.desc())
        return tx.execute(query).mappings().all()

    def version(self, tx, code, version):
        query = select(versions).where(versions.c.plan_code == code, versions.c.version == version)
        return tx.execute(query).mappings().one_or_none()

    def append(self, tx, snapshot):
        tx.execute(insert(versions).values(**snapshot))
