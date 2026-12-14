"""Visitor submissions: visits, surveys, polls, feedback, contact requests."""
from __future__ import annotations

from sqlalchemy import and_, insert, or_, select

from app.domain.metrics_filters import includes
from app.infrastructure.persistence.tables import submissions


class SqlSubmissionRepository:
    def get(self, tx, submission_id):
        row = tx.execute(select(submissions).where(submissions.c.id == submission_id)).mappings().first()
        return dict(row) if row else None

    def add(self, tx, row):
        tx.execute(insert(submissions).values(**row))

    def for_site(self, tx, site_id):
        return [dict(row) for row in tx.execute(select(submissions).where(submissions.c.site_id == site_id)).mappings().all()]

    def for_metrics(self, tx, site, aggregate, *, filters=None, site_ids=None):
        query = select(submissions)
        if aggregate and site['kind'] == 'event':
            query = query.where(submissions.c.event_id == site['id'])
        elif aggregate and site['kind'] == 'platform':
            pass
        else:
            query = query.where(or_(submissions.c.site_id == site['id'],
                                    and_(submissions.c.kind == 'feedback',
                                         submissions.c.target.startswith(site['id'] + ':', autoescape=True))))
        if site_ids is not None:
            query = query.where(submissions.c.site_id.in_(site_ids))
        selected = filters or {}
        if selected.get('kind'):
            query = query.where(submissions.c.kind == selected['kind'])
        if selected.get('source'):
            query = query.where(submissions.c.source == selected['source'])
        # Receipt timestamps are stored as ISO strings. Parse their instants so
        # offsets, Z and fractional precision cannot change date-boundary results.
        return [record for row in tx.execute(query).mappings()
                if includes(record := dict(row), selected)]

    def poll_payloads(self, tx, site_id, target, version):
        query = select(submissions.c.payload).where(submissions.c.site_id == site_id, submissions.c.kind == 'poll',
                                                    submissions.c.target == target, submissions.c.version == version)
        return list(tx.execute(query).scalars())
