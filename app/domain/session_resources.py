"""Room and speaker availability within a site and by explicit workspace references. Never link to private guest records."""
from __future__ import annotations

from datetime import datetime, timedelta
from hashlib import sha256
import json
import re
import unicodedata

from app.domain.errors import InvalidInput, fail

MAX_SPEAKERS = 12
_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹أإآٱى', '01234567890123456789ااااي')
_MARKS = re.compile(r'[\u0640\u064b-\u065f\u0670]')


class SessionConflict(InvalidInput):
    """The importer can point to the conflicting records without exposing names."""
    def __init__(self, category: str, first: str, second: str):
        super().__init__('SESSION_' + category + '_BUSY')
        self.sessions = [first, second]


def _key(label: str) -> str:
    return _MARKS.sub('', label).translate(_DIGITS).lower()


def _label(raw) -> str:
    if not isinstance(raw, str) or len(raw) > 240:
        fail('SESSION_RESOURCE_INVALID')
    value = unicodedata.normalize('NFKC', raw)
    if '|' in value or any(unicodedata.category(c) in ('Cc', 'Cf', 'Cs', 'Zp', 'Zl') for c in value):
        fail('SESSION_RESOURCE_INVALID')
    value = ' '.join(value.split())
    if not 1 <= len(value) <= 100 or not any(c.isalnum() for c in _key(value)):
        fail('SESSION_RESOURCE_INVALID')
    return value


def _ref(value):
    if value is None or value == '':
        return ''
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,39}', value.strip()):
        fail('SESSION_REF_INVALID')
    return value.strip().upper()


def _minutes(value):
    if value is None or value == '':
        return 0
    if type(value) not in (str, int) or not re.fullmatch(r'[0-9]{1,3}', str(value)) or int(value) > 240:
        fail('SESSION_BUFFER_INVALID')
    return int(value)


def session_fields(raw: dict) -> dict:
    """Canonical bounded fields. Keep unassigned legacy records unchanged."""
    room = raw.get('room')
    speakers = raw.get('speakers')
    if speakers is None or speakers == '':
        speakers = []
    if not isinstance(speakers, list) or len(speakers) > MAX_SPEAKERS:
        fail('SESSION_SPEAKERS_INVALID')
    names = [_label(speaker) for speaker in speakers]
    if len({_key(name) for name in names}) != len(names):
        fail('SESSION_SPEAKER_DUPLICATE')
    fields = {}
    if room is not None and room != '':
        fields['room'] = _label(room)
    if names:
        fields['speakers'] = names
    if fields:
        # A change marker for saved agendas. No labels are persisted in preferences.
        data = json.dumps(fields, ensure_ascii=False, sort_keys=True).encode('utf-8')
        fields['resource_revision'] = sha256(data).hexdigest()
    room_ref = _ref(raw.get('room_ref'))
    if room_ref:
        if not fields.get('room'):
            fail('SESSION_REF_INVALID')
        fields['room_ref'] = room_ref
    refs = raw.get('speaker_refs')
    if refs is not None and refs != '' and refs != []:
        if not isinstance(refs, list) or len(refs) != len(names):
            fail('SESSION_SPEAKER_REFS_INVALID')
        refs = [_ref(value) for value in refs]
        assigned = [ref for ref in refs if ref]
        if len(assigned) != len(set(assigned)):
            fail('SESSION_SPEAKER_REFS_INVALID')
        if assigned:
            fields['speaker_refs'] = refs
    buffer = _minutes(raw.get('buffer_minutes'))
    if buffer:
        if not fields:
            fail('SESSION_BUFFER_INVALID')
        fields['buffer_minutes'] = buffer
    return fields


def _slots(row, *, workspace=False):
    if row.get('kind') != 'session' or not row.get('enabled') or not (row.get('room') or row.get('speakers')):
        return
    if not row.get('start') or not row.get('end'):
        fail('SESSION_RESOURCE_TIMES_REQUIRED')
    start = datetime.fromisoformat(row['start'])
    try:
        free = datetime.fromisoformat(row['end']) + timedelta(minutes=row.get('buffer_minutes', 0))
    except OverflowError:
        fail('SESSION_BUFFER_INVALID')
    if not workspace:
        if row.get('room'):
            yield ('ROOM', 'label', _key(row['room'])), start, free
        for name in row.get('speakers', []):
            yield ('SPEAKER', 'label', _key(name)), start, free
    if row.get('room_ref'):
        yield ('ROOM', 'ref', row['room_ref']), start, free
    for ref in row.get('speaker_refs', []):
        if ref:
            yield ('SPEAKER', 'ref', ref), start, free


def check_session_availability(records: list[dict]) -> None:
    """A later booking may start at the exact release time, including turnaround."""
    slots = [(start, free, key, row['code']) for row in records for key, start, free in _slots(row)]
    last = {}
    for start, free, key, code in sorted(slots, key=lambda item: item[0]):
        previous = last.get(key)
        if previous and start < previous[0]:
            raise SessionConflict(key[0], previous[1], code)
        last[key] = free, code


def require_schedule_workspace(kind, tenant_id):
    if not tenant_id or kind != 'event':
        fail('SESSION_WORKSPACE_REQUIRED')


def workspace_slots(records):
    return any(row.get('room_ref') or row.get('speaker_refs') for row in records)


def check_workspace_availability(records, published_configs):
    """Compare only new bookings against other events. Never reveal peer identifiers."""
    from bisect import bisect_left
    windows = {}
    for row in records:
        for key, start, free in _slots(row, workspace=True):
            windows.setdefault(key, []).append((start, free))
    if not windows:
        return
    for intervals in windows.values():
        intervals.sort()
    for config in published_configs:
        for item in config.get('records', []):
            if not (item.get('room_ref') or item.get('speaker_refs')):
                continue
            for key, start, free in _slots(item, workspace=True):
                intervals = windows.get(key)
                if intervals:
                    # Candidate intervals already passed the within-event overlap check.
                    index = bisect_left(intervals, (free,)) - 1
                    if index >= 0 and start < intervals[index][1]:
                        fail('SESSION_WORKSPACE_' + key[0] + '_BUSY')
