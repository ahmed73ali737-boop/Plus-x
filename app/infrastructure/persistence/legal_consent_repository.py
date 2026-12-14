from sqlalchemy import insert, select, func
from app.infrastructure.persistence.legal_consent_tables import receipts


class SqlLegalConsent:
    def add(self, tx, row):
        tx.execute(insert(receipts).values(**row))

    def list(self, tx, site_id, offset, limit):
        # No subject IDs or response payloads enter the administrative listing.
        cols = [receipts.c[key] for key in ('id', 'submission_id', 'source_site_id', 'policy_site_id',
            'content_version', 'policy_version', 'policy_hash', 'kind', 'source', 'language', 'received_at')]
        return [dict(row) for row in tx.execute(select(*cols).where(receipts.c.policy_site_id == site_id).
            order_by(receipts.c.received_at.desc(), receipts.c.id.desc()).offset(offset).limit(limit)).mappings()]

    def get(self, tx, site_id, ident):
        row = tx.execute(select(receipts).where(receipts.c.policy_site_id == site_id, receipts.c.id == ident)).mappings().first()
        return dict(row) if row else None

    def summary(self, tx, site_id):
        return [dict(row) for row in tx.execute(select(receipts.c.policy_version, receipts.c.policy_hash,
            receipts.c.kind, receipts.c.source, func.count().label('receipts')).where(receipts.c.policy_site_id == site_id).
            group_by(receipts.c.policy_version, receipts.c.policy_hash, receipts.c.kind, receipts.c.source).
            order_by(receipts.c.policy_version.desc()).limit(300)).mappings()]
