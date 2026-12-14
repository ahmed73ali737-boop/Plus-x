"""Monotonic authorization generations shared by existing mutation adapters.

An authority row returning to its earlier visible fields must not revive an
old durable approval. These counters change in the same transaction as the
actual grant mutation. They grant no permission by themselves.
"""
import hashlib
import json
from sqlalchemy import Table, Column, String, Integer, CheckConstraint, select, and_, or_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.infrastructure.persistence.tables import metadata
from app.domain.errors import Conflict, fail

epochs = Table('px_authority_epochs', metadata,
    Column('kind', String(24), primary_key=True), Column('subject_id', String(64), primary_key=True),
    Column('revision', Integer, nullable=False), CheckConstraint('revision > 0'))


def membership_subject(organization_id, user_id):
    return hashlib.sha256(json.dumps([organization_id, user_id], separators=(',', ':')).encode()).hexdigest()


def bump(tx, kind, subject_id):
    factory = pg_insert if tx.dialect.name == 'postgresql' else sqlite_insert
    value = tx.execute(factory(epochs).values(kind=kind, subject_id=subject_id, revision=1).
        on_conflict_do_update(index_elements=['kind', 'subject_id'], set_={'revision': epochs.c.revision + 1},
                             where=epochs.c.revision < 2147483647).
        returning(epochs.c.revision)).scalar_one_or_none()
    if value is None:
        fail('AUTHORITY_GENERATION_LIMIT', Conflict)


def changed(previous, values, keys):
    return previous is not None and any(key in values and previous[key] != values[key] for key in keys)


def generations(tx, subjects):
    groups = {}
    for kind, ident in subjects:
        groups.setdefault(kind, set()).add(ident)
    if not groups:
        return {}
    conditions = [and_(epochs.c.kind == kind, epochs.c.subject_id.in_(sorted(ids))) for kind, ids in groups.items()]
    return {(row['kind'], row['subject_id']): row['revision'] for row in
            tx.execute(select(epochs).where(or_(*conditions))).mappings()}
