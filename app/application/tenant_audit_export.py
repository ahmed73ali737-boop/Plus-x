"""Prepare a complete bounded private snapshot before any bytes are delivered."""
import json

from app.application.ports import persistence
from app.application.tenant_audit import activity
from app.domain import now
from app.domain.tenant_audit import require_export_size

MAX_EXPORT_BYTES = 16 * 1024 * 1024
PAGE_SIZE = 250


def prepare(database, identify, tenant_id, action=None, actor_id=None):
    result = bytearray()
    def append(value):
        encoded = value.encode('utf-8')
        require_export_size(len(result) + len(encoded), MAX_EXPORT_BYTES)
        result.extend(encoded)
    with persistence.transactions.snapshot(database) as tx:
        user = identify(tx)
        filters = {k:v for k,v in (('action',action),('actor_id',actor_id)) if v is not None}
        header = dict(scope='complete_filtered_snapshot',tenant_id=tenant_id,
                      filters=filters,exported_at=now())
        append(json.dumps(header,ensure_ascii=False)[:-1]+',"events":[')
        count = 0
        cursor = {}
        while True:
            page = activity(tx,user,tenant_id,PAGE_SIZE,action,actor_id,**cursor)
            for event in page['events']:
                append((',' if count else '')+json.dumps(event,ensure_ascii=False,separators=(',',':')))
                count += 1
            if page['next_cursor'] is None:
                break
            cursor = page['next_cursor']
        append('],"count":'+str(count)+'}')
    return bytes(result)
