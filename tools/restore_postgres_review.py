"""Bounded, read-only fingerprint review of an isolated local PostgreSQL restore."""
import argparse
import json
import os
from pathlib import Path
import re
import sys

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.restore_database import DatabaseReview, Incomplete, MAX_TOTAL, MAX_VALUES


def validated_target(value):
    url = make_url(value)
    if (url.drivername != 'postgresql+psycopg' or url.query or url.host not in ('127.0.0.1','::1')
            or not re.fullmatch(r'px_(?:restore|rehearsal)_[0-9a-f]{32}', url.database or '')):
        raise ValueError('isolated restore required')
    return url


def fingerprints(data):
    if (not isinstance(data, list) or not 1 <= len(data) <= 100000
            or any(not isinstance(x, str) or not re.fullmatch('[a-f0-9]{64}', x) for x in data)
            or len(set(data)) != len(data)):
        raise ValueError('invalid fingerprint list')
    return set(data)


def _scan(connection, review, expected):
    connection.exec_driver_sql('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
    connection.exec_driver_sql("SET LOCAL search_path = pg_catalog")
    connection.exec_driver_sql("SET LOCAL statement_timeout = '20s'")
    connection.exec_driver_sql("SET LOCAL lock_timeout = '2s'")
    connection.exec_driver_sql("SET LOCAL row_security = off")
    if connection.exec_driver_sql('SELECT current_database()').scalar_one() != expected:
        raise Incomplete('wrong_target')
    catalog = connection.execute(text("""
        SELECT c.relname, c.relkind, a.attname, t.typname, t.typnamespace='pg_catalog'::regnamespace
        FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid
        LEFT JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped
        LEFT JOIN pg_type t ON t.oid=a.atttypid
        WHERE n.nspname='public' AND c.relkind IN ('r','m','f','p')
        ORDER BY c.oid,a.attnum LIMIT 20001
    """)).all()
    if not catalog or len(catalog)>20000:
        raise Incomplete('catalog_bounds')
    quote = connection.dialect.identifier_preparer.quote_identifier
    tables = {}
    for name, kind, column, typename, builtin in catalog:
        if kind != 'r' or not builtin or typename not in {
                'text','varchar','bpchar','json','jsonb','bytea','uuid','timestamp','timestamptz',
                'int2','int4','int8','numeric','float4','float8','bool','date','time'}:
            raise Incomplete('unsupported_relation_or_type')
        expr = "px_source." + quote(column)
        if typename != 'bytea':
            expr += '::text'
        tables.setdefault(name, []).append(expr)
    if len(tables)>1000:
        raise Incomplete('table_limit')
    for name, columns in tables.items():
        if len(columns)>256:
            raise Incomplete('column_limit')
        # Bound each row before transferring it. Reject large cells instead of truncating.
        sizes = '+'.join(f'coalesce(octet_length({c}),0)::bigint' for c in columns)
        query = ('SELECT px_sizes.size_bytes,'+','.join(f'CASE WHEN px_sizes.size_bytes<=1048576 THEN {c} END' for c in columns)
                 +' FROM ONLY public.'+quote(name)+' AS px_source CROSS JOIN LATERAL (SELECT '+sizes+
                 ' AS size_bytes) AS px_sizes LIMIT '+str(1+MAX_VALUES//len(columns)))
        with connection.exec_driver_sql(query, execution_options={'stream_results':True,'max_row_buffer':8}) as rows:
            for size, *values in rows:
                review.total += size
                if size > 1048576 or review.total > MAX_TOTAL:
                    raise Incomplete('database_bytes_limit')
                for value in values:
                    review._value(value)
        review.images += 1


def compare(engine, excluded):
    target = validated_target(engine.url)
    review = DatabaseReview(fingerprints(excluded))
    try:
        with engine.connect() as connection:
            _scan(connection, review, target.database)
    except Incomplete as exc:
        review.reasons[str(exc)] += 1
    except Exception:
        review.reasons['unreadable_or_incomplete'] += 1
    if not review.values:
        review.reasons['no_values'] += 1
    return dict(scope='public_regular_tables', checked_tables=review.images, checked_values=review.values,
                checked_bytes=review.total, reappeared_values=review.matches, unresolved=dict(review.reasons),
                blocked=bool(review.matches or review.reasons), deleted_records=0, production_approved=False)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fingerprints', type=Path)
    args=parser.parse_args()
    try:
        if args.fingerprints.stat().st_size > 8 << 20:
            raise ValueError()
        data=json.loads(args.fingerprints.read_text(encoding='utf-8'))
        target=validated_target(os.environ['PX_ISOLATED_RESTORE_URL'])
        db=create_engine(target, connect_args={'connect_timeout':5})
        try:
            report=compare(db, data)
        finally:
            db.dispose()
    except Exception:
        print(json.dumps(dict(blocked=True, error='RESTORE_REVIEW_UNAVAILABLE')))
        return 2
    print(json.dumps(report, sort_keys=True))
    return int(report['blocked'])


if __name__=='__main__':
    sys.exit(main())
