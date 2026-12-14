"""Definition lifecycle, receipt integrity and independent review policies."""
from app.domain import metadata_authority as access, metadata_definitions as rules
from app.domain.errors import Conflict, DomainError, Forbidden, NotFound, fail

MAX_REVIEWS = 1024


def require_owner(ctx):
    if not ctx['owner']:
        fail('METADATA_OWNER_REQUIRED', Forbidden)


def participants(row):
    return ({*row['contributors'], row.get('submitted_by'), row.get('reviewer_id')} - {None}) if row else set()


def require_locked(ctx, row):
    if row is None:
        fail('METADATA_DEFINITION_NOT_FOUND', NotFound)
    if not participants(row) <= ctx['_locked_actor_ids']:
        fail('METADATA_AUTHORITY_CHANGED', Conflict)



def review_reason(ctx, row, review):
    if (row['status'] != 'submitted' or not review or review['status'] != 'pending'
            or row['revision'] != review['submitted_revision']):
        return 'METADATA_REVIEW_NOT_PENDING'
    try:
        author = access.principal(ctx, review['submitted_by'])
        reviewer = access.principal(ctx, review['reviewer_id'])
    except DomainError:
        return 'METADATA_REVIEW_AUTHORITY_CHANGED'
    if (not author['owner'] or not author['write_allowed'] or not reviewer['write_allowed']
            or author['scope_fingerprint'] != review['submitted_scope']
            or reviewer['scope_fingerprint'] != review['reviewer_scope']
            or review['reviewer_id'] in set(review['contributors']) | {review['submitted_by']}
            or any(ctx['_authority_fingerprints'].get(ident) != stamp
                   for ident, stamp in review['contributor_authorities'].items())):
        return 'METADATA_REVIEW_AUTHORITY_CHANGED'
    if (rules.schema_digest(review['schema']) != review['hash']
            or rules.schema_digest(row['draft_schema']) != review['hash']):
        return 'METADATA_REVIEW_SCHEMA_CHANGED'
    return None


def assigned(ctx, row):
    return bool(row['status'] == 'submitted' and row['reviewer_id'] == ctx['actor_id']
                and row['reviewer_scope'] == ctx['scope_fingerprint'])


def discoverable(ctx, row):
    if ctx['owner'] or assigned(ctx, row):
        return True
    schema = row.get('published_schema')
    # Creator/assignee are record-relative rights. Discovery reveals only type
    # metadata; runtime still filters each actual record and every field.
    return bool(schema and any(role in ('member', 'creator', 'assignee')
                               for role in schema['access']['read']) or access.allowed(ctx, row, 'create'))


def require_visible(ctx, row):
    if not discoverable(ctx, row):
        fail('METADATA_DEFINITION_NOT_FOUND', NotFound)


def require_definition(row):
    if row is None:
        fail('METADATA_DEFINITION_NOT_FOUND', NotFound)


def require_version(row):
    if row is None:
        fail('METADATA_VERSION_NOT_FOUND', NotFound)


def require_reference(target):
    if target is None or target['status'] == 'archived':
        fail('METADATA_REFERENCE_DEFINITION_UNAVAILABLE', NotFound)


def require_replay(old, digest, ctx):
    if old:
        if old['request_hash'] != digest:
            fail('METADATA_REQUEST_KEY_CONFLICT', Conflict)
        if old['scope_fingerprint'] != ctx['scope_fingerprint']:
            fail('METADATA_AUTHORITY_CHANGED', Conflict)


def require_revision_applied(applied):
    if not applied:
        fail('METADATA_REVISION_CONFLICT', Conflict)


def require_new_code(existing):
    if existing:
        fail('METADATA_CODE_EXISTS', Conflict)


def require_capacity(count):
    if count >= rules.MAX_DEFINITIONS:
        fail('METADATA_DEFINITION_LIMIT', Conflict)


def require_review_capacity(count):
    if count >= MAX_REVIEWS:
        fail('METADATA_REVIEW_LIMIT', Conflict)


def require_editable(row):
    if row['status'] in ('submitted', 'archived'):
        fail('METADATA_DEFINITION_STATE', Conflict)


def require_identity(schema, row):
    if schema['code'] != row['code'] or schema['family'] != row['family']:
        fail('METADATA_DEFINITION_IDENTITY_IMMUTABLE', Conflict)


def draft_contributors(ctx, row):
    contributors = sorted(({ctx['actor_id']} if row['status'] == 'published' else set(row['contributors']) | {ctx['actor_id']}))
    if len(contributors) > rules.MAX_CONTRIBUTORS:
        fail('METADATA_CONTRIBUTOR_LIMIT', Conflict)
    return contributors


def submission_contributors(ctx, row, reviewer_id):
    if row['status'] not in ('draft', 'rejected'):
        fail('METADATA_DEFINITION_STATE', Conflict)
    contributors = sorted(set(row['contributors']) | {ctx['actor_id']})
    if len(contributors) > rules.MAX_CONTRIBUTORS:
        fail('METADATA_CONTRIBUTOR_LIMIT', Conflict)
    if reviewer_id in contributors:
        fail('METADATA_INDEPENDENT_REVIEW_REQUIRED', Forbidden)
    return contributors


def require_decision(body):
    if body['decision'] not in ('approve', 'reject'):
        fail('METADATA_DECISION_INVALID')


def require_reviewer(ctx, row, review):
    if not review or ctx['actor_id'] != review['reviewer_id']:
        fail('METADATA_REVIEWER_REQUIRED', Forbidden)
    if ctx['actor_id'] in set(review['contributors']) | {review['submitted_by']}:
        fail('METADATA_INDEPENDENT_REVIEW_REQUIRED', Forbidden)
    blocked = review_reason(ctx, row, review)
    if blocked:
        fail(blocked, Conflict)


def next_version(row):
    version = (row['published_version'] or 0) + 1
    if version > rules.MAX_VERSIONS:
        fail('METADATA_VERSION_LIMIT', Conflict)
    return version


def require_review_scope(review, ctx):
    if (not review or review['reviewer_id'] != ctx['actor_id']
            or review['reviewer_scope'] != ctx['scope_fingerprint']):
        fail('METADATA_REVIEW_AUTHORITY_CHANGED', Conflict)


def require_withdrawable(row, review):
    if row['status'] != 'submitted' or review is None or review['status'] != 'pending':
        fail('METADATA_DEFINITION_STATE', Conflict)
