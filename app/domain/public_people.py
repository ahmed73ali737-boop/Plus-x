"""Allowlisted public people and versioned participation visibility rules."""
from __future__ import annotations

from urllib.parse import quote

from app.domain.authorization import active_window
from app.domain.sites import public_path

PUBLIC_PARTICIPATION_POLICIES = ('archive-v1', 'active-v1')


def participation_policy(config: dict) -> str:
    """Missing policy preserves existing archives; unknown versions fail closed."""
    value = config.get('public_participation_policy', 'archive-v1')
    return value if value in PUBLIC_PARTICIPATION_POLICIES else ''


def public_person_participation(participation: dict, policy: str, at: str) -> bool:
    if participation.get('status', 'active') != 'active':
        return False
    if policy == 'archive-v1':
        # The event's operational dates do not revoke directory consent. This
        # also allows an opted-in upcoming speaker to appear before an event.
        return True
    return policy == 'active-v1' and active_window(participation, at)


def public_person(row: dict, agency: dict, event_slug: str) -> dict:
    """Project only display fields; never copy a stored person/organization row."""
    config = agency['published_config']
    return {
        'id': row['id'], 'name': row['name'], 'job_title': row.get('job_title') or '',
        'person_role': row['person_role'],
        'organization': {
            'id': row['organization_id'], 'slug': row['organization_slug'], 'name': row['organization_name'],
        },
        'agency': {
            'id': agency['id'], 'slug': agency['slug'], 'title': config['title'],
            'logo': config.get('logo', ''), 'primary': config.get('primary', '#176B73'),
        },
        'participation': {
            'id': row['participation_id'], 'event_id': row['event_id'],
            'participation_type': row['participation_type'], 'booth': row.get('booth') or '',
            'summary': row.get('summary') or '',
        },
        'detail_path': public_path(agency, event_slug) + '#person/' + quote(row['id'], safe=''),
    }
