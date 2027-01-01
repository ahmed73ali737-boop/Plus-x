"""Anonymous read models: the public site bundle and public poll results."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

from app.application import ad_campaigns
from app.application.access import get_site
from app.application.event_visibility import require_active_event
from app.domain.sites import require_active_site_resource
from app.application.event_visibility import event_id_for_site, get_visibility, is_public_event, require_public_event
from app.application.ports import persistence
from app.application.publishing import get_site_version
from app.domain import now
from app.domain.legal_consent import policy_projection
from app.domain.public_people import participation_policy, public_person, public_person_participation
from app.domain.site_config import public_config_without_answer_keys
from app.domain.sites import event_status, require_published_config
from app.domain.surveys import ballot_items


def _child_card(child: dict, participation) -> dict:
    config = require_published_config(child['published_config'])
    return {
        'id': child['id'], 'slug': child['slug'], 'version': child['published_version'],
        'title': config['title'], 'subtitle': config['subtitle'],
        'description': config['description'], 'logo': config['logo'], 'primary': config['primary'],
        'rating_criteria': config.get('rating_criteria', []),
        'rating_scoring': config.get('rating_scoring', 'arithmetic'), 'participation': participation,
        'legal_policy': policy_projection(child['id'], child['published_version'], config),
    }


def _public_events(tx) -> list[dict]:
    current_time = datetime.now(timezone.utc)
    events = []
    for event in persistence.sites.published_events(tx):
        if not is_public_event(tx, event['id']):
            continue
        config = get_site_version(tx, event)['config']
        events.append({
            'id': event['id'], 'slug': event['slug'], 'title': config['title'], 'subtitle': config['subtitle'],
            'start': config['start'], 'end': config['end'], 'cover': config['cover'],
            'cover_type': config.get('cover_type', 'image'),
            'location': config.get('location', ''),
            'status': event_status(config, current_time),
        })
    return events


def _participations_by_agency(rows: list[dict], event_id: str) -> dict:
    result = {}
    for participation in sorted(rows, key=lambda row: row['id']):
        if participation['event_id'] == event_id:
            result.setdefault(participation['agency_site_id'], participation)
    return result


def _public_agency_scope(tx, event_id, agency_ids, participations, policy, at) -> tuple[set, set]:
    organization_by_agency = {agency_id: participation['organization_id']
                              for agency_id, participation in participations.items()}
    resources = persistence.access.public_agency_ids(
        tx, event_id, agency_ids, organization_by_agency=organization_by_agency)
    if policy == 'archive-v1':
        return resources, resources
    active_organizations = persistence.site_admin.active_organization_ids(
        tx, [organization_by_agency[agency_id] for agency_id in resources if agency_id in organization_by_agency])
    visible = {
        agency_id for agency_id in resources if agency_id in participations
        and participations[agency_id]['organization_id'] in active_organizations
        and public_person_participation(participations[agency_id], policy, at)
    }
    return resources, visible


def build_public_bundle(tx, site, public_origin: str, draft: bool = False, *, authorized_event_id: str | None = None,
                        source: str = 'web'):
    event_id = event_id_for_site(tx, site)
    # The internal invitation endpoint may pass this only after validating the
    # invitation credential. Public routes must never forward a client parameter.
    if not draft and (not event_id or authorized_event_id != event_id):
        require_public_event(tx, event_id)
    else:
        require_active_event(tx, event_id)
    if draft:
        current = {'config': site['draft'], 'version': site['published_version'], 'published_at': None}
    else:
        current = get_site_version(tx, site)
    event = None
    event_site = site if site['kind'] == 'event' else None
    if site['event_id'] and site['id'] != site['event_id']:
        parent = get_site(tx, site['event_id'])
        event_site = parent
        if parent['published_version']:
            event = {'id': parent['id'], 'slug': parent['slug'], 'version': parent['published_version'],
                     'config': public_config_without_answer_keys(get_site_version(tx, parent)['config'])}
            event['legal_policy'] = policy_projection(parent['id'], parent['published_version'], event['config'])
    parent_id = site['event_id'] or site['id']
    event_config = current['config'] if site['kind'] == 'event' else event['config'] if event else {}
    policy = participation_policy(event_config)
    at = now()
    # Two set-based reads replace 2N child queries.
    participations = _participations_by_agency(persistence.sites.participations_of_children(tx, parent_id), parent_id)
    child_rows = persistence.sites.published_agency_children(tx, parent_id)
    agency_ids = [child['id'] for child in child_rows]
    if site['kind'] == 'agency':
        agency_ids.append(site['id'])
    resource_agencies, allowed_agencies = _public_agency_scope(
        tx, parent_id, agency_ids, participations, policy, at)
    if site['kind'] == 'agency':
        # Editors can inspect a draft outside its public participation window.
        # This exception never bypasses tenant/resource ownership or person consent.
        require_active_site_resource(site['id'] in (resource_agencies if draft else allowed_agencies))
    children = [_child_card(child, participations.get(child['id']))
                for child in child_rows if child['id'] in allowed_agencies]
    people = []
    # Anonymous routes have already rejected private events. Preview/invitation
    # reads have a different authority and must not turn into public directories.
    event_visible = not (event_site and (draft or authorized_event_id == event_id)
                         and get_visibility(tx, event_id) == 'private')
    people_visible = bool(event_site and event_site['published_version'] and event_visible)
    if people_visible:
        people_agencies = allowed_agencies if site['kind'] == 'event' else (
            {site['id']} if site['kind'] == 'agency' else set())
        people_agencies = {
            agency_id for agency_id in people_agencies if agency_id in participations
            and public_person_participation(participations[agency_id], policy, at)
        }
        agency_by_id = {child['id']: child for child in child_rows if child['id'] in people_agencies}
        rows = persistence.site_admin.public_people(
            tx, parent_id, list(agency_by_id),
            participation_ids=[participations[agency_id]['id'] for agency_id in agency_by_id])
        people = [public_person(row, agency_by_id[row['agency_site_id']], event_site['slug']) for row in rows]
    events = _public_events(tx) if site['kind'] == 'platform' else []
    visibility_reason = ''
    if not site['published_version']:
        visibility_reason = 'SITE_NOT_PUBLISHED'
    elif event_site and not event_site['published_version']:
        visibility_reason = 'EVENT_NOT_PUBLISHED'
    elif not event_visible:
        visibility_reason = 'EVENT_PRIVATE'
    elif site['kind'] == 'agency' and site['id'] not in allowed_agencies:
        visibility_reason = 'PARTICIPATION_NOT_PUBLIC'
    config = current['config'] if draft else public_config_without_answer_keys(current['config'])
    if site['kind'] == 'event' and not draft and not authorized_event_id:
        site_calendar = (get_visibility(tx, site['id']) == 'public'
                         and any(s['key'] == 'event' and s['enabled'] for s in config.get('sections', [])))
    else:
        site_calendar = False
    campaign_projection = None
    if not draft:
        config, campaign_projection = ad_campaigns.public_projection(tx, site, config, source=source, at=at)
        if event:
            # Parent context is not another ad placement. Its bound creatives
            # are delivered only on their own approved site's public surface.
            event['config'], _ = ad_campaigns.public_projection(
                tx, parent, event['config'], source=source, at=at, embedded=True)
    return {
        'id': site['id'], 'slug': site['slug'], 'kind': site['kind'], 'event_id': site['event_id'],
        'version': current['version'], 'schedule_feed': site_calendar,
        'config': config, 'ad_campaigns': campaign_projection,
        'legal_policy': policy_projection(site['id'], current['version'], current['config'], current['published_at']),
        'published_at': current['published_at'], 'event': event, 'agencies': children, 'events': events,
        'people': people, 'public_participation_policy': policy,
        'public_visibility': {'visible': not visibility_reason, 'reason': visibility_reason},
        'preview': draft, 'draft': draft, 'public_origin': public_origin,
    }


def require_public_ad_scope(tx, site):
    """The same public page/parent/participation guard used for ad refresh and facts."""
    event_id = event_id_for_site(tx, site)
    require_public_event(tx, event_id)
    if site['kind'] == 'agency':
        require_active_site_resource(bool(event_id and site['parent_id'] == event_id))
        parent = get_site(tx, event_id)
        event_config = get_site_version(tx, parent)['config'] if parent['published_version'] else {}
        participations = _participations_by_agency(
            persistence.access.participations_for_agency_site(tx, site['id']), event_id)
        _, allowed = _public_agency_scope(
            tx, event_id, [site['id']], participations, participation_policy(event_config), now())
        require_active_site_resource(site['id'] in allowed)
    return get_site_version(tx, site)


def build_public_ad_projection(tx, site, *, source='web'):
    current = require_public_ad_scope(tx, site)
    config, projection = ad_campaigns.public_projection(tx, site, current['config'], source=source)
    return {'id': site['id'], 'version': current['version'],
            'records': [record for record in config['records'] if record['kind'] == 'ad'],
            'ad_campaigns': projection}


def _shows_public_results(question: dict) -> bool:
    return (question.get('kind') == 'poll' and question.get('enabled') is True
            and question.get('show_results') is True and question.get('poll_style') != 'secret')


def build_public_poll_results(tx, site):
    event_id = event_id_for_site(tx, site)
    require_public_event(tx, event_id)
    if site['kind'] == 'agency':
        require_active_site_resource(bool(event_id and site['parent_id'] == event_id))
        parent = get_site(tx, event_id)
        event_config = get_site_version(tx, parent)['config'] if parent['published_version'] else {}
        participations = _participations_by_agency(
            persistence.access.participations_for_agency_site(tx, site['id']), event_id)
        _, allowed = _public_agency_scope(
            tx, event_id, [site['id']], participations, participation_policy(event_config), now())
        require_active_site_resource(site['id'] in allowed)
    config = get_site_version(tx, site)['config']
    result = {}
    for question in config['records']:
        if not _shows_public_results(question):
            continue
        counts, ballots = Counter(), 0
        for payload in persistence.submissions.poll_payloads(tx, site['id'], question['code'], site['published_version']):
            ballots += 1
            for item in ballot_items(question.get('qtype'), payload['answer']):
                counts[str(item)] += 1
        result[question['code']] = {'counts': dict(counts), 'ballots': ballots,
                                    'percent_denominator': 'ballots; multi-choice can exceed 100%'}
    return {'as_of': now(), 'version': site['published_version'], 'polls': result}
