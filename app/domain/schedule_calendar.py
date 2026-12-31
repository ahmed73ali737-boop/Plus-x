"""An RFC 5545 snapshot of the public programme, independent of the visitor's device."""
from datetime import datetime, timezone
import json
import re
from urllib.parse import quote


def _text(value):
    value = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]', '', value or '')
    value = re.sub(r'([\\;,])', r'\\\1', value)
    return re.sub(r'\r\n?|\n|\u2028|\u2029', r'\\n', value)


def _fold(line):
    size = 0
    out = []
    for char in line:
        width = len(char.encode('utf8'))
        if size + width > 75:
            out.append('\r\n ')
            size = 1
        out.append(char)
        size += width
    return ''.join(out)


def _utc(value):
    date = datetime.fromisoformat(value).astimezone(timezone.utc)
    return date.isoformat(timespec='seconds').replace('-', '').replace(':', '').replace('+0000', 'Z')


def calendar_bytes(bundle, origin):
    """Input is the authorized public projection only. No personal reminders, codes or private links."""
    config = bundle['config']
    title = _text(config['title'])
    stamp = _utc(bundle['published_at'])
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Eventna//Public Agenda//AR',
             'CALSCALE:GREGORIAN', 'NAME:' + title, 'X-WR-CALNAME:' + title]
    origin = origin.rstrip('/')
    for row in config['records']:
        if row['kind'] != 'session' or not row['enabled'] or not row.get('start'):
            continue
        try:
            start = _utc(row['start'])
            end = _utc(row['end']) if row.get('end') else None
        except (ValueError, OverflowError):
            continue
        if end and end <= start:
            continue
        identity = json.dumps([origin, bundle['id'], row['code']], separators=(',', ':'), ensure_ascii=False)
        uid = quote(identity, safe="!'()*-._~") + '@eventna.invalid'
        lines.extend(['BEGIN:VEVENT', 'UID:' + uid, 'DTSTAMP:' + stamp, 'SEQUENCE:' + str(bundle['version']),
                      'LAST-MODIFIED:' + stamp, 'DTSTART:' + start])
        if end:
            lines.append('DTEND:' + end)
        lines.append('SUMMARY:' + _text(row['title']))
        place = list(dict.fromkeys(filter(None, [row.get('room'), config.get('location')])))
        if place:
            lines.append('LOCATION:' + _text(' · '.join(place)))
        names = '، '.join(row.get('speakers', []))
        description = '\n'.join(filter(None, ['المتحدثون · ' + names if names else '', row.get('body')]))
        if description:
            lines.append('DESCRIPTION:' + _text(description))
        lines.extend(['URL:' + origin + '/e/' + quote(bundle['slug'], safe=''), 'END:VEVENT'])
    return ('\r\n'.join(map(_fold, lines + ['END:VCALENDAR'])) + '\r\n').encode()
