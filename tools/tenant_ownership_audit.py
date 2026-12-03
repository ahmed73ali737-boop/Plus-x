"""Print a read-only inventory for an operator's review of legacy tenant ownership."""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
import sys

from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError


PROJECTIONS = {
    'px_sites': 'id, kind, parent_id, event_id',
    'px_organizations': 'id',
    'px_event_participations': 'id, event_id, organization_id, agency_site_id',
    'px_users': 'id, scope_id',
    'px_devices': 'id, site_id',
}
BUCKETS = {'event':'event_ids', 'agency':'agency_ids', 'organization':'organization_ids'}


class AuditInputError(Exception):
    """Safe diagnostic containing no database URL, query result or native error."""


@contextmanager
def read_snapshot(path, postgres_url):
    if path is not None:
        path = Path(path).resolve()
        if not path.is_file():
            raise AuditInputError('SQLite snapshot file does not exist.')
        if any(Path(str(path)+suffix).exists() for suffix in ('-wal','-shm','-journal')):
            raise AuditInputError('Use a complete offline SQLite backup with no sidecar files.')
        # A user-supplied, immutable snapshot allows SQLite to operate without
        # creating journal or shared-memory files, even in a writable directory.
        uri = path.as_uri()+'?mode=ro&immutable=1'
        engine = create_engine('sqlite://', creator=lambda:sqlite3.connect(uri, uri=True))
    else:
        if not postgres_url:
            raise AuditInputError('Set DATABASE_URL to the PostgreSQL audit connection.')
        url = make_url(postgres_url)
        if url.get_backend_name() != 'postgresql':
            raise AuditInputError('PostgreSQL URL required for --postgres.')
        engine = create_engine(url)
    try:
        with engine.connect() as conn:
            if conn.dialect.name == 'postgresql':
                conn.exec_driver_sql('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            else:
                conn.exec_driver_sql('PRAGMA query_only=ON')
                conn.exec_driver_sql('BEGIN')
            yield conn
            # Connection close rolls back the read transaction.
    finally:
        engine.dispose()


def components(graph):
    result = []
    seen = set()
    for start in sorted(graph):
        if start in seen:
            continue
        group = {key:[] for key in BUCKETS.values()}
        pending = [start]
        seen.add(start)
        while pending:
            node = pending.pop()
            group[BUCKETS[node[0]]].append(node[1])
            for neighbor in graph[node]:
                if neighbor not in seen:
                    seen.add(neighbor)
                    pending.append(neighbor)
        for ids in group.values():
            ids.sort()
        result.append(group)
    return result


def inventory(conn):
    present = set(inspect(conn).get_table_names())
    missing = sorted(PROJECTIONS.keys()-present)
    if missing:
        raise AuditInputError('Required legacy tables missing: '+', '.join(missing))
    # Table/column names come only from the fixed allowlist. Do not load the
    # application, reflect all columns, or materialize full operational records.
    rows = {table:[dict(row) for row in conn.exec_driver_sql(
        f'SELECT {columns} FROM {table} ORDER BY id').mappings()]
        for table,columns in PROJECTIONS.items()}
    sites = {row['id']:row for row in rows['px_sites']}
    org_ids = {row['id'] for row in rows['px_organizations']}
    site_ids = defaultdict(list)
    graph = {('organization',oid):set() for oid in org_ids}
    for row in sites.values():
        kind = row['kind'] if row['kind'] in ('platform','event','agency') else 'unknown'
        site_ids[kind].append(row['id'])
        if kind in ('event','agency'):
            graph[(kind,row['id'])] = set()
    issues = []

    def check_site(source, row, field, *, expected=None, optional=False):
        target = row[field]
        if target is None:
            reason = None if optional else 'missing_required_reference'
        elif target not in sites:
            reason = 'dangling_reference'
        elif expected and sites[target]['kind'] != expected:
            reason = 'wrong_site_kind'
        else:
            return target
        if reason:
            issues.append(dict(source=source,source_id=row['id'],field=field,target_id=target,reason=reason))
        return None

    def edge(left,right):
        graph[left].add(right)
        graph[right].add(left)

    for site in sites.values():
        sid = site['id']
        kind = site['kind']
        parent = check_site('site',site,'parent_id',expected={'agency':'event','event':'platform'}.get(kind),
                            optional=kind not in ('event','agency'))
        event = check_site('site',site,'event_id',expected='event',optional=kind not in ('event','agency'))
        if kind == 'agency':
            for eid in {parent,event}-{None}:
                edge(('agency',sid),('event',eid))
            if parent and event and parent != event:
                issues.append(dict(source='site',source_id=sid,field='event_id',target_id=event,reason='parent_event_mismatch'))
        if kind == 'event' and event and event != sid:
            issues.append(dict(source='site',source_id=sid,field='event_id',target_id=event,reason='event_self_mismatch'))
            edge(('event',sid),('event',event))

    org_events = defaultdict(set)
    participations = rows['px_event_participations']
    for row in participations:
        event = check_site('participation',row,'event_id',expected='event')
        agency = check_site('participation',row,'agency_site_id',expected='agency',optional=True)
        org = row['organization_id']
        if org not in org_ids:
            issues.append(dict(source='participation',source_id=row['id'],field='organization_id',target_id=org,
                               reason='dangling_reference' if org is not None else 'missing_required_reference'))
        else:
            if event:
                org_events[org].add(event)
                edge(('organization',org),('event',event))
            if agency:
                edge(('organization',org),('agency',agency))
        if event and agency:
            edge(('event',event),('agency',agency))
            if sites[agency]['event_id'] != event:
                issues.append(dict(source='participation',source_id=row['id'],field='agency_site_id',target_id=agency,
                                   reason='agency_event_mismatch'))

    for user in rows['px_users']:
        check_site('user',user,'scope_id',optional=True)
    for device in rows['px_devices']:
        check_site('device',device,'site_id')
    personal = None
    if 'px_self_certificates' in present:
        personal = conn.exec_driver_sql('SELECT COUNT(*) FROM px_self_certificates').scalar_one()

    groups = components(graph)
    standalone = {value:sorted(ident for (kind,ident),adjacent in graph.items() if kind==key and not adjacent)
                  for key,value in BUCKETS.items()}
    return {
        'schema':'plusx.tenant-ownership-audit/1', 'mode':'assessment_only',
        'database':conn.dialect.name,
        'counts':{'sites':len(sites),'platforms':len(site_ids['platform']),'events':len(site_ids['event']),
                  'agencies':len(site_ids['agency']),'unknown_sites':len(site_ids['unknown']),
                  'organizations':len(org_ids),'participations':len(participations),'users':len(rows['px_users']),
                  'devices':len(rows['px_devices']),'personal_certificates':personal,'components':len(groups)},
        'platform_site_ids':site_ids['platform'],'unknown_site_ids':site_ids['unknown'],
        'sites':[{'id':s['id'],'parent_id':s['parent_id'],'event_id':s['event_id']} for s in sites.values()],
        'participations':participations,'users':rows['px_users'],'devices':rows['px_devices'],
        'components':groups,'standalone':standalone,'reference_issues':issues,
        'multi_event_organizations':[{'organization_id':oid,'event_ids':sorted(events)}
                                    for oid,events in sorted(org_events.items()) if len(events)>1],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--sqlite-snapshot',type=Path,help='Existing checkpointed offline SQLite backup')
    source.add_argument('--postgres',action='store_true',help='Read one consistent snapshot using DATABASE_URL')
    args = parser.parse_args(argv)
    try:
        with read_snapshot(args.sqlite_snapshot,os.environ.get('DATABASE_URL')) as conn:
            report = inventory(conn)
    except AuditInputError as error:
        print(str(error), file=sys.stderr)
        return 2
    except (SQLAlchemyError, sqlite3.Error, OSError, ValueError, ImportError):
        print('Unable to read the ownership inventory. Check the connection, read permissions and schema.', file=sys.stderr)
        return 2
    json.dump(report,sys.stdout,ensure_ascii=False,indent=2)
    print()
    return 0


if __name__=='__main__':
    raise SystemExit(main())
