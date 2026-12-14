"""Authorization facts: assignments, organization memberships and participations."""
from __future__ import annotations

from sqlalchemy import select

from app.infrastructure.persistence.tables import assignments, event_participations, memberships


def _all(tx, query):
    return [dict(row) for row in tx.execute(query).mappings().all()]


class SqlAccessRepository:
    def participations_for_agency_site(self, tx, site_id):
        return _all(tx, select(event_participations).where(event_participations.c.agency_site_id == site_id))

    def memberships_in(self, tx, user_id, organization_ids):
        return _all(tx, select(memberships).where(memberships.c.user_id == user_id,
                                                  memberships.c.organization_id.in_(organization_ids)))

    def assignments(self, tx, user_id, site_id, roles=None):
        query = select(assignments).where(assignments.c.user_id == user_id, assignments.c.site_id == site_id)
        if roles is not None:
            query = query.where(assignments.c.role.in_(tuple(roles)))
        return _all(tx, query)

    def user_assignments_with_roles(self, tx, user_id, roles):
        return _all(tx, select(assignments).where(assignments.c.user_id == user_id,
                                                  assignments.c.role.in_(tuple(roles))))

    def active_membership_org_ids(self, tx, user_id, roles):
        query = select(memberships.c.organization_id).where(
            memberships.c.user_id == user_id, memberships.c.status == 'active', memberships.c.role.in_(tuple(roles)))
        return list(tx.execute(query).scalars().all())

    def participations_of(self, tx, organization_ids, agency_site_id, *, active_only=False):
        query = select(event_participations).where(event_participations.c.organization_id.in_(organization_ids),
                                                   event_participations.c.agency_site_id == agency_site_id)
        if active_only:
            query = query.where(event_participations.c.status == 'active')
        return _all(tx, query)

    def has_active_membership(self, tx, user_id, organization_id=None, role=None):
        query = select(memberships.c.user_id).where(memberships.c.user_id == user_id, memberships.c.status == 'active')
        if organization_id is not None:
            query = query.where(memberships.c.organization_id == organization_id)
        if role is not None:
            query = query.where(memberships.c.role == role)
        return tx.execute(query).first() is not None

    def membership_role(self, tx, user_id, organization_id, *, for_update=False):
        query = select(memberships.c.role).where(memberships.c.user_id == user_id,
                                                 memberships.c.organization_id == organization_id,
                                                 memberships.c.status == 'active')
        if for_update:
            query = query.with_for_update()
        return tx.execute(query).scalar()

    def organization_in_event(self, tx, organization_id, event_id):
        query = select(event_participations.c.id).where(event_participations.c.organization_id == organization_id,
                                                        event_participations.c.event_id == event_id)
        return tx.execute(query).first() is not None

    def resource_cutover_active(self, tx):
        from app.infrastructure.persistence.resource_ownership_tables import resource_cutover
        return tx.execute(select(resource_cutover.c.id)).first() is not None

    def resource_tenant(self, tx, kind, resource_id):
        from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships as resources
        return tx.execute(select(resources.c.tenant_id).where(resources.c.kind == kind,
            resources.c.resource_id == resource_id)).scalar_one_or_none()

    def tenant_resource_authority(self, tx, tenant_id, user_id=None):
        from app.infrastructure.persistence.tenant_tables import tenant_ownerships, tenant_memberships
        from app.infrastructure.persistence.tables import users
        # Same first lock as tenant suspension/removal: mutation and revocation
        # serialize before membership is observed, including the absence case.
        owner = tx.execute(select(tenant_ownerships).where(
            tenant_ownerships.c.tenant_id == tenant_id).with_for_update()).mappings().first()
        if not owner or owner['state'] != 'active':
            return False
        if user_id is None:
            return True
        member = tx.execute(select(tenant_memberships.c.user_id).join(users,
            users.c.id == tenant_memberships.c.user_id).where(
            tenant_memberships.c.tenant_id == tenant_id, tenant_memberships.c.user_id == user_id,
            users.c.active == 1).with_for_update(of=tenant_memberships)).first()
        return member is not None

    def bind_resource(self, tx, kind, resource_id, tenant_id):
        from sqlalchemy import insert
        from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships
        tx.execute(insert(resource_ownerships).values(kind=kind,resource_id=resource_id,tenant_id=tenant_id))
    def public_agency_ids(self, tx, event_id, agency_ids, *, organization_by_agency=None):
        """Mapped pages and their linked organizations share active event ownership."""
        from sqlalchemy import or_, and_
        from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships as resources, resource_cutover
        from app.infrastructure.persistence.tenant_tables import tenant_ownerships
        agency_ids = set(agency_ids)
        if not agency_ids:
            return set()
        organization_by_agency = organization_by_agency or {}
        organization_ids = {organization_by_agency[rid] for rid in agency_ids if rid in organization_by_agency}
        scopes = [
            and_(resources.c.kind == 'event', resources.c.resource_id == event_id),
            and_(resources.c.kind == 'agency', resources.c.resource_id.in_(agency_ids)),
        ]
        if organization_ids:
            scopes.append(and_(resources.c.kind == 'organization', resources.c.resource_id.in_(organization_ids)))
        rows = tx.execute(select(resources).where(or_(*scopes))).mappings().all()
        mapped = {(row['kind'], row['resource_id']): row['tenant_id'] for row in rows}
        tenant_id = mapped.get(('event', event_id))
        if tenant_id is None:
            cutover = tx.execute(select(resource_cutover.c.id)).first() is not None
            return set() if cutover else {
                rid for rid in agency_ids if ('agency', rid) not in mapped
                and (rid not in organization_by_agency
                     or ('organization', organization_by_agency[rid]) not in mapped)
            }
        # Lock the same owner row as suspension; no per-child authorization reads.
        owner = tx.execute(select(tenant_ownerships.c.state).where(
            tenant_ownerships.c.tenant_id == tenant_id).with_for_update()).scalar_one_or_none()
        if owner != 'active':
            return set()
        return {
            rid for rid in agency_ids if mapped.get(('agency', rid)) == tenant_id
            and (rid not in organization_by_agency
                 or mapped.get(('organization', organization_by_agency[rid])) == tenant_id)
        }
