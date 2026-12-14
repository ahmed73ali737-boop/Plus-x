"""Local SQL metadata adapter; mutations run beneath the shared tenant lock."""
import json
from sqlalchemy import func, insert, select, update

from app.domain.errors import Unavailable, fail
from app.infrastructure.persistence.metadata_definition_tables import definitions, receipts, reviews, versions


def row(value):
    if value is None:
        return None
    result = dict(value)
    for name in ('draft_schema', 'published_schema', 'schema', 'contributors', 'contributor_authorities', 'author_receipt', 'approver_receipt'):
        if isinstance(result.get(name), str):
            try:
                result[name] = json.loads(result[name])
            except (ValueError, TypeError):
                fail('METADATA_STORED_SCHEMA_INVALID', Unavailable)
    return result


def one(tx, statement):
    return row(tx.execute(statement).mappings().first())


def scoped(table, tenant_id, definition_id):
    return (table.c.tenant_id == tenant_id, table.c.definition_id == definition_id)


class SqlMetadataDefinitions:
    def get(self, tx, tenant_id, definition_id, lock=False):
        query = select(definitions).where(definitions.c.tenant_id == tenant_id, definitions.c.id == definition_id)
        return one(tx, query.with_for_update() if lock else query)

    def by_code(self, tx, tenant_id, code):
        return one(tx, select(definitions).where(definitions.c.tenant_id == tenant_id, definitions.c.code == code))

    def list(self, tx, tenant_id):
        return [row(item) for item in tx.execute(select(definitions).where(definitions.c.tenant_id == tenant_id)
                                                .order_by(definitions.c.code, definitions.c.id)).mappings()]

    def add(self, tx, value):
        tx.execute(insert(definitions).values(**value))

    def update(self, tx, tenant_id, definition_id, revision, changes):
        return tx.execute(update(definitions).where(definitions.c.tenant_id == tenant_id,
            definitions.c.id == definition_id, definitions.c.revision == revision, definitions.c.revision < 2147483647)
            .values(**changes, revision=revision + 1).returning(definitions.c.id)).first() is not None

    def version(self, tx, tenant_id, definition_id, version):
        return one(tx, select(versions).where(*scoped(versions, tenant_id, definition_id), versions.c.version == version))

    def versions(self, tx, tenant_id, definition_id):
        return [row(item) for item in tx.execute(select(versions).where(*scoped(versions, tenant_id, definition_id))
                                                .order_by(versions.c.version.desc())).mappings()]

    def versions_page(self, tx, tenant_id, definition_id, before=None, limit=20):
        # Select only safe summaries. Schema and authority receipts are never
        # fetched by a history-list operation, including the detail's first page.
        columns = [versions.c[name] for name in ('version', 'hash', 'created_at', 'created_by', 'approved_by')]
        query = select(*columns).where(*scoped(versions, tenant_id, definition_id))
        if before is not None:
            query = query.where(versions.c.version < before)
        return [dict(item) for item in tx.execute(query.order_by(versions.c.version.desc()).limit(limit + 1)).mappings()]

    def version_count(self, tx, tenant_id, definition_id):
        return tx.execute(select(func.count()).select_from(versions).where(*scoped(versions, tenant_id, definition_id))).scalar_one()

    def publish(self, tx, value):
        # There is intentionally no update/delete method for a published version.
        tx.execute(insert(versions).values(**value))

    def review(self, tx, tenant_id, definition_id, review_id):
        if review_id is None:
            return None
        return one(tx, select(reviews).where(*scoped(reviews, tenant_id, definition_id), reviews.c.id == review_id))

    def reviews(self, tx, tenant_id, definition_id, limit=50):
        return [row(item) for item in tx.execute(select(reviews).where(*scoped(reviews, tenant_id, definition_id))
            .order_by(reviews.c.submitted_revision.desc()).limit(limit)).mappings()]

    def reviews_page(self, tx, tenant_id, definition_id, before=None, limit=50):
        columns = [reviews.c[name] for name in ('id', 'submitted_revision', 'submitted_by', 'reviewer_id', 'status',
                                                'created_at', 'decided_by', 'decided_at', 'published_version', 'reason')]
        query = select(*columns).where(*scoped(reviews, tenant_id, definition_id))
        if before is not None:
            query = query.where(reviews.c.submitted_revision < before)
        return [dict(item) for item in tx.execute(query.order_by(reviews.c.submitted_revision.desc()).limit(limit + 1)).mappings()]

    def review_count(self, tx, tenant_id, definition_id):
        return tx.execute(select(func.count()).select_from(reviews).where(*scoped(reviews, tenant_id, definition_id))).scalar_one()

    def add_review(self, tx, value):
        tx.execute(insert(reviews).values(**value))

    def decide_review(self, tx, tenant_id, definition_id, review_id, changes):
        # The submitted schema/hash/authority receipts are immutable after insert.
        if set(changes) - {'status', 'decided_by', 'decided_at', 'reason', 'published_version'}:
            raise ValueError('metadata review mutation fields')
        return tx.execute(update(reviews).where(*scoped(reviews, tenant_id, definition_id), reviews.c.id == review_id,
            reviews.c.status == 'pending').values(**changes).returning(reviews.c.id)).first() is not None

    def receipt(self, tx, tenant_id, actor_id, request_key):
        return one(tx, select(receipts).where(receipts.c.tenant_id == tenant_id, receipts.c.actor_id == actor_id,
                                              receipts.c.request_key == request_key))

    def add_receipt(self, tx, value):
        tx.execute(insert(receipts).values(**value))

    def authority_facts(self, tx, tenant_id, actor_ids):
        from app.infrastructure.persistence.authority_epochs import generations, membership_subject
        from app.infrastructure.persistence.tenant_tables import tenant_memberships
        stamps = dict(tx.execute(select(tenant_memberships.c.user_id, tenant_memberships.c.joined_at).where(
            tenant_memberships.c.tenant_id == tenant_id, tenant_memberships.c.user_id.in_(actor_ids))).all())
        epochs = generations(tx, [('user', ident) for ident in actor_ids] +
            [('tenant_membership', membership_subject(tenant_id, ident)) for ident in actor_ids])
        return {ident: {'membership_stamp': stamps.get(ident), 'user_epoch': epochs.get(('user', ident), 0),
            'membership_epoch': epochs.get(('tenant_membership', membership_subject(tenant_id, ident)), 0)} for ident in actor_ids}

    def lock_session(self, tx, token_hash):
        from app.infrastructure.persistence.tables import sessions
        return one(tx, select(sessions).where(sessions.c.token_hash == token_hash).with_for_update())

    def reviewer_candidates(self, tx, tenant_id, limit=201):
        from app.infrastructure.persistence.tables import users
        from app.infrastructure.persistence.tenant_tables import tenant_memberships
        return [dict(item) for item in tx.execute(select(users.c.id, users.c.name).select_from(tenant_memberships)
            .join(users, users.c.id == tenant_memberships.c.user_id).where(tenant_memberships.c.tenant_id == tenant_id,
                users.c.active == 1, users.c.must_change_password == 0).order_by(users.c.name, users.c.id).limit(limit)).mappings()]
