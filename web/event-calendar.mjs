/** Local RFC 5545 export. Pass public, event-scoped IDs and published text only. */
const ISO = /^(\d{4}-\d\d-\d\d)T(\d\d):(\d\d)(?::(\d\d)(?:\.\d{1,9})?)?(Z|[+-](\d\d):(\d\d))$/;
const encoder = new TextEncoder();

function utc(date) {
  return date.toISOString().slice(0, 19).replace(/[-:]/g, '') + 'Z';
}

function timestamp(value) {
  const match = typeof value === 'string' && ISO.exec(value);
  if (!match) return null;
  const [, day, hour, minute, second = 0, , offsetHours = 0, offsetMinutes = 0] = match;
  if (day.startsWith('0000') || hour > 23 || minute > 59 || second > 59 ||
      offsetMinutes > 59 || offsetHours * 60 + Number(offsetMinutes) > 14 * 60) return null;
  // Date parsing normalizes some impossible dates, e.g. 31 April.
  const midnight = new Date(day + 'T00:00:00Z');
  if (!Number.isFinite(+midnight) || !midnight.toISOString().startsWith(day)) return null;
  const date = new Date(value);
  if (!Number.isFinite(+date) || date.getUTCFullYear() < 1 || date.getUTCFullYear() > 9999) return null;
  return utc(date);
}

function text(value) {
  if (typeof value !== 'string') return '';
  return value.replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]/g, '')
    .replace(/[\\;,]/g, '\\$&').replace(/\r\n?|\n|\u2028|\u2029/g, '\\n');
}

function eventUrl(value) {
  if (typeof value !== 'string' || !/^https?:\/\//i.test(value) || /[\x00-\x20\\]/.test(value)) return '';
  try {
    const url = new URL(value);
    if (url.username || url.password) return '';
    // Public event/agency paths only. No invitation, pass, guest or preview links.
    if (!/^\/e\/[a-z0-9][a-z0-9-]{1,70}(?:\/p\/[a-z0-9][a-z0-9-]{1,70})?\/?$/.test(url.pathname)) return '';
    return url.origin + url.pathname;
  } catch {
    return '';
  }
}

function eventData(entry) {
  if (!entry || typeof entry !== 'object') return null;
  const {id, title, start, end} = entry;
  if (typeof id !== 'string' && !Number.isSafeInteger(id)) return null;
  if (!String(id).trim() || /[\x00-\x1f\x7f]/.test(id) || !text(title).trim()) return null;
  const from = timestamp(start);
  const until = end == null || end === '' ? null : timestamp(end);
  // UTC values have fixed precision, so comparison is independent of device time zone.
  if (!from || (end != null && end !== '' && (!until || until <= from))) return null;
  let uid;
  try { uid = encodeURIComponent(id) + '@eventna.invalid'; }
  catch { return null; }
  return {uid, from, until};
}

export function canAddToCalendar(entry) {
  return eventData(entry) !== null;
}

function fold(line) {
  if (encoder.encode(line).length <= 75) return line;
  let result = '', used = 0;
  for (const character of line) {
    const size = encoder.encode(character).length;
    if (used + size > 75) {
      result += '\r\n ';
      used = 1; // The continuation space counts toward the octet limit.
    }
    result += character;
    used += size;
  }
  return result;
}

export function calendarText(entries, now = new Date(), reminderMinutes = 0, calendarName = '') {
  if (![0, 10, 15, 30, 60].includes(reminderMinutes)) throw new RangeError('CALENDAR_INVALID_REMINDER');
  if (!Array.isArray(entries) || !entries.length) throw new RangeError('CALENDAR_EMPTY');
  const lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Eventna//Public Agenda//AR', 'CALSCALE:GREGORIAN'];
  // RFC 7986 and clients that still use the older calendar name extension.
  const name = text(calendarName).trim();
  if (name) lines.push('NAME:' + name, 'X-WR-CALNAME:' + name);
  const stamp = utc(now);
  const seen = new Set();
  for (const entry of entries) {
    const data = eventData(entry);
    if (!data) throw new RangeError('CALENDAR_INVALID_ENTRY');
    if (seen.has(data.uid)) throw new RangeError('CALENDAR_DUPLICATE_ID');
    seen.add(data.uid);
    lines.push('BEGIN:VEVENT', 'UID:' + data.uid, 'DTSTAMP:' + stamp, 'DTSTART:' + data.from);
    if (Number.isSafeInteger(entry.sequence) && entry.sequence >= 0 && entry.sequence <= 2147483647) {
      lines.push('SEQUENCE:' + entry.sequence);
    }
    if (data.until) lines.push('DTEND:' + data.until);
    lines.push('SUMMARY:' + text(entry.title));
    const location = text(entry.location), description = text(entry.description), url = eventUrl(entry.url);
    if (location) lines.push('LOCATION:' + location);
    if (description) lines.push('DESCRIPTION:' + description);
    if (url) lines.push('URL:' + url);
    if (reminderMinutes) {
      lines.push('BEGIN:VALARM','ACTION:DISPLAY','TRIGGER:-PT'+reminderMinutes+'M',
        'DESCRIPTION:'+text(entry.title),'END:VALARM');
    }
    lines.push('END:VEVENT');
  }
  lines.push('END:VCALENDAR');
  return lines.map(fold).join('\r\n') + '\r\n';
}
