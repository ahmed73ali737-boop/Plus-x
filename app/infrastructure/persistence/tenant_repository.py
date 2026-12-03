from sqlalchemy import case, delete, insert, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.infrastructure.persistence.tables import users
from app.infrastructure.persistence.tenant_tables import tenant_invitations as invites, tenant_memberships as members, tenants


def insert_once(tx, table, values, keys):
    factory = postgres_insert if tx.dialect.name == 'postgresql' else sqlite_insert
    statement = factory(table).values(**values).on_conflict_do_nothing(index_elements=keys)
    # psycopg may report -1 for INSERT rowcount, including a conflict/no-op.
    return tx.execute(statement.returning(*table.primary_key.columns)).first() is not None


class SqlTenantRepository:
    def create(self, tx, row):
        added = insert_once(tx, tenants, row, ['owner_user_id', 'request_key'])
        if added:
            self.join(tx, row['id'], row['owner_user_id'], row['created_at'])
        return tx.execute(select(tenants.c.id, tenants.c.name).where(
            tenants.c.owner_user_id == row['owner_user_id'], tenants.c.request_key == row['request_key']
        )).mappings().one(), added

    def join(self, tx, tenant_id, user_id, at):
        insert_once(tx, members, dict(tenant_id=tenant_id, user_id=user_id, joined_at=at), ['tenant_id','user_id'])

    def scope(self, tx, user_id, tenant_id=None):
        role = case((tenants.c.owner_user_id == members.c.user_id, 'owner'), else_='member').label('role')
        query = (select(tenants.c.id, tenants.c.name, role).select_from(tenants).join(members,members.c.tenant_id==tenants.c.id).join(users, users.c.id==members.c.user_id)
                 .where(members.c.user_id==user_id, users.c.active==1))
        if tenant_id is not None:
            query = query.where(tenants.c.id==tenant_id)
        return tx.execute(query.order_by(tenants.c.name,tenants.c.id)).mappings().all()

    def members(self, tx, tenant_id, viewer=None):
        role = case((tenants.c.owner_user_id == members.c.user_id,'owner'),else_='member').label('role')
        query = (select(members.c.user_id, users.c.name, role).select_from(members).join(users,users.c.id==members.c.user_id).join(tenants,tenants.c.id==members.c.tenant_id)
                 .where(members.c.tenant_id==tenant_id, users.c.active==1))
        if viewer is not None:
            query = query.where(members.c.user_id==viewer)
        return tx.execute(query.order_by(users.c.name,members.c.user_id)).mappings().all()

    def remove_member(self, tx, tenant_id, user_id):
        return tx.execute(delete(members).where(members.c.tenant_id==tenant_id,members.c.user_id==user_id)).rowcount

    def issue(self, tx, row):
        tx.execute(insert(invites).values(**row))

    def invitations(self, tx, tenant_id, at):
        return tx.execute(select(invites.c.id,invites.c.expires_at).where(
            invites.c.tenant_id==tenant_id, invites.c.accepted_by.is_(None),
            invites.c.revoked_at.is_(None), invites.c.expires_at>at
        ).order_by(invites.c.expires_at)).mappings().all()

    def invitation(self, tx, token_digest):
        return tx.execute(select(invites.c.tenant_id,tenants.c.name,invites.c.accepted_by,invites.c.revoked_at,
                                 invites.c.expires_at).select_from(invites).join(tenants,tenants.c.id==invites.c.tenant_id).where(invites.c.token_digest==token_digest)
                          ).mappings().first()

    def claim(self, tx, token_digest, user_id, at):
        return tx.execute(update(invites).where(invites.c.token_digest==token_digest,
            invites.c.accepted_by.is_(None), invites.c.revoked_at.is_(None),invites.c.expires_at>at)
            .values(accepted_by=user_id).returning(invites.c.tenant_id)).scalar_one_or_none()

    def revoke(self, tx, tenant_id, invite_id, at):
        return tx.execute(update(invites).where(invites.c.tenant_id==tenant_id,invites.c.id==invite_id,
            invites.c.accepted_by.is_(None),invites.c.revoked_at.is_(None)).values(revoked_at=at)).rowcount
