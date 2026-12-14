from sqlalchemy import case, delete, insert, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.infrastructure.persistence.tables import users
from app.infrastructure.persistence.tenant_tables import tenant_invitations as invites, tenant_memberships as members, tenants, tenant_ownerships as ownerships, tenant_ownership_transfers as transfers


def insert_once(tx, table, values, keys):
    factory = postgres_insert if tx.dialect.name == 'postgresql' else sqlite_insert
    statement = factory(table).values(**values).on_conflict_do_nothing(index_elements=keys)
    # psycopg may report -1 for INSERT rowcount, including a conflict/no-op.
    return tx.execute(statement.returning(*table.primary_key.columns)).first() is not None


class SqlTenantRepository:
    def overview(self,tx,tenant_id,at):
        from app.infrastructure.persistence.tenant_overview_queries import overview
        return overview(tx,tenant_id,at)

    def directory(self,tx,limit,after,query,state):
        from app.infrastructure.persistence.tenant_overview_queries import directory
        return directory(tx,limit,after,query,state)

    def create(self, tx, row):
        added = insert_once(tx, tenants, row, ['owner_user_id', 'request_key'])
        if added:
            tx.execute(insert(ownerships).values(tenant_id=row['id'],user_id=row['owner_user_id'],revision=1))
            self.join(tx, row['id'], row['owner_user_id'], row['created_at'])
        return tx.execute(select(tenants.c.id, tenants.c.name).where(
            tenants.c.owner_user_id == row['owner_user_id'], tenants.c.request_key == row['request_key']
        )).mappings().one(), added

    def join(self, tx, tenant_id, user_id, at):
        added = insert_once(tx, members, dict(tenant_id=tenant_id, user_id=user_id, joined_at=at), ['tenant_id','user_id'])
        if added:
            from app.infrastructure.persistence.authority_epochs import bump, membership_subject
            bump(tx, 'tenant_membership', membership_subject(tenant_id, user_id))
        return added

    def scope(self, tx, user_id, tenant_id=None):
        role = case((ownerships.c.user_id == members.c.user_id, 'owner'), else_='member').label('role')
        query = (select(tenants.c.id, tenants.c.name, role, ownerships.c.state, ownerships.c.state_revision).select_from(tenants).join(ownerships,ownerships.c.tenant_id==tenants.c.id).join(members,members.c.tenant_id==tenants.c.id).join(users, users.c.id==members.c.user_id)
                 .where(members.c.user_id==user_id, users.c.active==1))
        if tenant_id is not None:
            query = query.where(tenants.c.id==tenant_id)
        return tx.execute(query.order_by(tenants.c.name,tenants.c.id)).mappings().all()

    def members(self, tx, tenant_id, viewer=None):
        role = case((ownerships.c.user_id == members.c.user_id,'owner'),else_='member').label('role')
        query = (select(members.c.user_id, users.c.name, role).select_from(members).join(users,users.c.id==members.c.user_id).join(tenants,tenants.c.id==members.c.tenant_id).join(ownerships,ownerships.c.tenant_id==tenants.c.id)
                 .where(members.c.tenant_id==tenant_id, users.c.active==1))
        if viewer is not None:
            query = query.where(members.c.user_id==viewer)
        return tx.execute(query.order_by(users.c.name,members.c.user_id)).mappings().all()

    def remove_member(self, tx, tenant_id, user_id):
        removed = tx.execute(delete(members).where(members.c.tenant_id==tenant_id,
            members.c.user_id==user_id).returning(members.c.user_id)).scalar_one_or_none()
        if removed is not None:
            from app.infrastructure.persistence.authority_epochs import bump, membership_subject
            bump(tx, 'tenant_membership', membership_subject(tenant_id, user_id))
        return 1 if removed is not None else 0

    def issue(self, tx, row):
        tx.execute(insert(invites).values(**row))

    def invitations(self, tx, tenant_id, at):
        return tx.execute(select(invites.c.id,invites.c.expires_at).where(
            invites.c.tenant_id==tenant_id, invites.c.accepted_by.is_(None),
            invites.c.revoked_at.is_(None), invites.c.expires_at>at
        ).order_by(invites.c.expires_at)).mappings().all()

    def invitation(self, tx, token_digest):
        return tx.execute(select(invites.c.tenant_id,tenants.c.name,invites.c.accepted_by,invites.c.revoked_at,
                                 invites.c.expires_at,ownerships.c.state).select_from(invites).join(tenants,tenants.c.id==invites.c.tenant_id).join(ownerships,ownerships.c.tenant_id==invites.c.tenant_id).where(invites.c.token_digest==token_digest)
                          ).mappings().first()

    def claim(self, tx, token_digest, user_id, at):
        return tx.execute(update(invites).where(invites.c.token_digest==token_digest,
            invites.c.accepted_by.is_(None), invites.c.revoked_at.is_(None),invites.c.expires_at>at)
            .values(accepted_by=user_id).returning(invites.c.tenant_id)).scalar_one_or_none()

    def revoke(self, tx, tenant_id, invite_id, at):
        return tx.execute(update(invites).where(invites.c.tenant_id==tenant_id,invites.c.id==invite_id,
            invites.c.accepted_by.is_(None),invites.c.revoked_at.is_(None)).values(revoked_at=at)).rowcount

    def lock_owner(self, tx, tenant_id):
        # PostgreSQL waits then returns the committed current owner. SQLite's
        # engine BEGIN IMMEDIATE reserves the writer before any authorization.
        return tx.execute(select(ownerships).where(ownerships.c.tenant_id==tenant_id)
                          .with_for_update()).mappings().first()

    def set_lifecycle(self, tx, tenant_id, state):
        tx.execute(update(ownerships).where(ownerships.c.tenant_id==tenant_id)
                   .values(state=state,state_revision=ownerships.c.state_revision+1))

    def membership_stamp(self, tx, tenant_id, user_id):
        return tx.execute(select(members.c.joined_at).join(users,users.c.id==members.c.user_id)
                          .where(members.c.tenant_id==tenant_id,members.c.user_id==user_id,
                                 users.c.active==1)).scalar_one_or_none()

    def transfer(self, tx, tenant_id, ident):
        return tx.execute(select(transfers).where(transfers.c.tenant_id==tenant_id,
                                                  transfers.c.id==ident)).mappings().first()

    def transfer_by_key(self, tx, tenant_id, uid, key):
        return tx.execute(select(transfers).where(transfers.c.tenant_id==tenant_id,
            transfers.c.from_user_id==uid,transfers.c.request_key==key)).mappings().first()

    def pending_transfer(self, tx, tenant_id, at):
        return tx.execute(select(transfers).where(transfers.c.tenant_id==tenant_id,
            transfers.c.accepted_at.is_(None),transfers.c.cancelled_at.is_(None),
            transfers.c.expires_at>at)).mappings().first()

    def add_transfer(self, tx, row):
        tx.execute(insert(transfers).values(**row))

    def cancel_transfer(self, tx, ident, at):
        tx.execute(update(transfers).where(transfers.c.id==ident).values(cancelled_at=at))

    def accept_transfer(self, tx, row, at):
        tx.execute(update(ownerships).where(ownerships.c.tenant_id==row['tenant_id'])
                   .values(user_id=row['to_user_id'],revision=ownerships.c.revision+1))
        tx.execute(update(transfers).where(transfers.c.id==row['id']).values(accepted_at=at))
