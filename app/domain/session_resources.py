"""Room and speaker availability in one site's schedule. Never link to private guest records."""
from __future__ import annotations

from datetime import datetime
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
    return fields


def check_session_availability(records: list[dict]) -> None:
    """Chronological sweep, half-open intervals. Separate namespaces for rooms and people."""
    programmed = []
    for row in records:
        if row['kind'] != 'session' or not row['enabled'] or not (row.get('room') or row.get('speakers')):
            continue
        if not row['start'] or not row['end']:
            fail('SESSION_RESOURCE_TIMES_REQUIRED')
        programmed.append((datetime.fromisoformat(row['start']), datetime.fromisoformat(row['end']), row))
    last = {}
    for start, end, row in sorted(programmed, key=lambda item: item[0]):
        resources = [('ROOM', row['room'])] if row.get('room') else []
        resources.extend(('SPEAKER', name) for name in row.get('speakers', []))
        for category, label in resources:
            key = category, _key(label)
            previous = last.get(key)
            if previous and start < previous[0]:
                raise SessionConflict(category, previous[1], row['code'])
            last[key] = end, row['code']
