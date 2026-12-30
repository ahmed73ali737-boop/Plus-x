import assert from 'node:assert/strict';
import {calendarText, canAddToCalendar} from '../web/event-calendar.mjs';

const now = new Date('2028-02-29T08:09:10.123Z');
const event = {
  id: 'demo:welcome', title: 'جلسة الافتتاح', start: '2028-03-01T01:15:00+03:00',
  end: '2028-03-01T01:30:00+03:00', location: 'صالة ١, عدن',
  description: 'عرض; نقاش\r\nأسئلة', url: 'https://events.example.org/e/demo?preview=secret#visitor',
};
const render = entry => calendarText([entry], now);
const unfold = raw => raw.replaceAll('\r\n ', '');
const output = render(event);
assert.equal(canAddToCalendar(event), true);
assert.equal(unfold(output), [
  'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Eventna//Public Agenda//AR', 'CALSCALE:GREGORIAN',
  'BEGIN:VEVENT', 'UID:demo%3Awelcome@eventna.invalid', 'DTSTAMP:20280229T080910Z',
  'DTSTART:20280229T221500Z', 'DTEND:20280229T223000Z', 'SUMMARY:جلسة الافتتاح',
  'LOCATION:صالة ١\\, عدن', 'DESCRIPTION:عرض\\; نقاش\\nأسئلة', 'URL:https://events.example.org/e/demo',
  'END:VEVENT', 'END:VCALENDAR', '',
].join('\r\n'));

const second = {id: 'demo:closing', start: '2028-03-01T00:01:02.999999-04:30', title: 'الختام'};
const two = calendarText([event, second], now);
assert.equal(two.match(/BEGIN:VEVENT/g).length, 2);
assert.equal(two.match(/DTEND:/g).length, 1);
assert.match(two, /DTSTART:20280301T043102Z/);
assert.equal(two.match(/DTSTAMP:20280229T080910Z/g).length, 2);
const changed = {...second, title: 'تعديل', start: '2028-03-02T14:05Z', end: ''};
assert.equal(render(second).match(/^UID:.+/m)[0], render(changed).match(/^UID:.+/m)[0]);
assert.throws(() => calendarText([], now), /CALENDAR_EMPTY/);
assert.throws(() => calendarText([second, changed], now), /CALENDAR_DUPLICATE_ID/);

for (const start of [
  null, '', '2028-01-01', '2028-02-29T11:01', '2027-02-29T08:45Z', '2028-04-31T08:45Z',
  '2028-00-04T08:45Z', '2028-12-31T24:00:00Z', '2028-12-31T00:60:00Z',
  '2028-06-01T10:00:00+14:01', '2028-06-01T10:00:00+03:60', '2028-01-01T09:00:00Z\r\nEND:VEVENT',
]) {
  const bad = {...second, start};
  assert.equal(canAddToCalendar(bad), false);
  assert.throws(() => calendarText([event, bad], now), /CALENDAR_INVALID_ENTRY/);
}
for (const invalid of [null, {}, {...event, id: ''}, {...event, title: '  '}, {...event, end: false},
  {...event, end: '2028-02-29T22:15Z'}, {...event, end: '2028-03-01T02:00+04:00'}]) {
  assert.equal(canAddToCalendar(invalid), false);
  assert.throws(() => render(invalid), /CALENDAR_INVALID_ENTRY/);
}

const title = 'ب'.repeat(33) + '📆 جلسة 🇾🇪 '.repeat(24);
const long = render({...event, title, id: title});
assert.match(long, /\r\n /);
assert.ok(unfold(long).includes('SUMMARY:' + title + '\r\n'));
for (const line of long.split('\r\n')) {
  assert.ok(Buffer.byteLength(line) <= 75);
  assert.equal(Buffer.from(line).toString(), line);
  assert.doesNotMatch(line, /[\r\n]/);
}

const hostile = unfold(render({...event, title: 'A\\B,C;D\r\nBEGIN:VALARM\rACTION:DISPLAY\x00',
  description: 'سطر\nATTENDEE:mailto:test@example.org', token: 'secret', phone: '+967123456'}));
assert.ok(hostile.includes('SUMMARY:A\\\\B\\,C\\;D\\nBEGIN:VALARM\\nACTION:DISPLAY'));
assert.doesNotMatch(hostile, /^BEGIN:VALARM|^ACTION:|^ATTENDEE:|\x00|secret|\+967123456/m);
for (const url of ['javascript:alert(1)', 'file:///e/demo', 'https://user:secret@events.example.org/e/demo',
  'https://events.example.org/invite/secret', 'https://events.example.org/e/demo/pass/secret',
  'https://events.example.org/e/demo\r\nATTENDEE:test', '/e/demo']) {
  assert.doesNotMatch(render({...event, url}), /^URL:|secret/m);
}
assert.match(render({...event, url: 'https://events.example.org/e/demo/p/agency-01?ref=secret'}),
  /^URL:https:\/\/events\.example\.org\/e\/demo\/p\/agency-01\r?$/m);
assert.doesNotMatch(render(event), /^BEGIN:VALARM/m);
const reminders = calendarText([event, {...event, id:'second'}], now, 15);
assert.equal(reminders.match(/^BEGIN:VALARM/gm).length, 2);
assert.equal(reminders.match(/^TRIGGER:-PT15M/gm).length, 2);
assert.throws(()=>calendarText([event], now, '15'), /CALENDAR_INVALID_REMINDER/);
console.log('PASS public calendar UTC, Arabic text, byte folding, identity, time ranges and privacy');
