"""Operator-only scheduler state, independent of application schema bootstrap."""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
from pathlib import Path
import os
import tempfile

from sqlalchemy import Column, JSON, MetaData, String, Table, select

schema = MetaData()
states = Table('px_billing_scan_state', schema,
               Column('stream', String(32), primary_key=True),
               Column('snapshot', JSON, nullable=False))


class Busy(Exception):
    pass


def _windows_lock(handle, runtime):
    import errno
    handle.seek(0)
    try:
        runtime.locking(handle.fileno(), runtime.LK_NBLCK, 1)
    except OSError as exc:
        if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
            raise Busy from None
        raise


@contextmanager
def exclusive(engine):
    # Serialize both queues and modes. A single connection owns the lock and
    # all business transactions. Never reconnect mid-pass after losing it.
    if engine.dialect.name == 'sqlite':
        database = Path(engine.url.database).resolve(strict=True)
        # SQLite uses its own Windows byte ranges. Keep the nonblocking
        # scheduler lock in a stable sibling file, never unlink on release.
        windows = os.name == 'nt'
        target = database.with_name(database.name + '.billing.lock') if windows else database
        with target.open('a+b' if windows else 'rb') as handle:
            if windows:
                import msvcrt
                _windows_lock(handle, msvcrt)
            else:
                import fcntl
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise Busy from None
            with engine.connect() as connection:
                yield connection
    elif engine.dialect.name == 'postgresql':
        with engine.connect() as connection:
            try:
                with connection.begin():
                    if not connection.exec_driver_sql(
                            'SELECT pg_try_advisory_lock(1886938488, 101)').scalar_one():
                        raise Busy
                yield connection
            finally:
                # Close the physical session instead of pooling a session lock.
                connection.invalidate()
    else:
        raise ValueError('unsupported scheduler database')


class Manual:
    """Use the locked session while retaining one commit per command."""
    def __init__(self, connection):
        self.connection = connection

    @contextmanager
    def begin(self):
        if self.connection.invalidated:
            raise RuntimeError('lock lost')
        with self.connection.begin():
            yield self.connection


class Page:
    """Keep the worker's per-row rollback boundaries inside a page commit."""
    def __init__(self, connection):
        self.connection = connection

    @contextmanager
    def begin(self):
        with self.connection.begin_nested():
            yield self.connection


def record(connection, stream, previous, cursor, result):
    outcomes = []
    for row in result['outcomes']:
        ref = row.get('id') or row['tenant_id']
        outcomes.append(dict(ref=sha256(ref.encode()).hexdigest()[:16],
                             code=row.get('code') or row.get('status'),
                             receipt=row.get('receipt_hash')))
    event = dict(at=datetime.now(timezone.utc).isoformat(), checked=result.get('checked', 0),
                 errors=result['errors'], outcomes=outcomes, error=result.get('error'),
                 complete=cursor is None)
    # A later successful page must not hide an earlier error in this sweep.
    sweep_errors = previous.get('sweep_errors', 0) + event['errors']
    snapshot = dict(
        last_complete=event['at'] if cursor is None else previous.get('last_complete'),
        sweep_started=(None if cursor is None else previous.get('sweep_started') or event['at']),
        sweep_errors=0 if cursor is None else sweep_errors,
        last_sweep_errors=sweep_errors if cursor is None else previous.get('last_sweep_errors', 0),
        receipts=previous.get('receipts', 0) + sum(bool(item['receipt']) for item in outcomes),
        attempts=previous.get('attempts', 0) + len(outcomes),
        after=cursor or '', pages=previous.get('pages', 0) + int(not event['error']),
        cycles=previous.get('cycles', 0) + int(cursor is None),
        errors=previous.get('errors', 0) + event['errors'],
        recent=[event, *previous.get('recent', [])[:19]])
    if previous:
        written = connection.execute(states.update().where(
            states.c.stream == stream).values(snapshot=snapshot))
        if written.rowcount != 1:
            raise RuntimeError('checkpoint disappeared')
    else:
        connection.execute(states.insert().values(stream=stream, snapshot=snapshot))
    return snapshot


def load_checkpoint(connection, stream):
    row = connection.execute(select(states.c.snapshot).where(
        states.c.stream == stream)).one_or_none()
    if row is None:
        return {}
    return validate(row[0])


def validate(saved):
    # A damaged cursor is not an instruction to repeat a financial scan.
    if (not isinstance(saved, dict) or not isinstance(saved.get('after'), str)
            or len(saved['after']) > 64 or not isinstance(saved.get('recent'), list)
            or not saved['recent'] or any(type(saved.get(k)) is not int or saved[k] < 0
                                          for k in ('cycles', 'pages', 'errors'))):
        raise ValueError('invalid checkpoint')
    for event in saved['recent']:
        if (not isinstance(event, dict) or not isinstance(event.get('at'), str)
                or datetime.fromisoformat(event['at']).tzinfo is None
                or type(event.get('errors')) is not int or type(event.get('checked')) is not int
                or not isinstance(event.get('outcomes'), list)):
            raise ValueError('invalid history')
    return saved


def resume(engine, stream, fetch, scan, pages, minimum_interval=0):
    with exclusive(engine) as connection:
        with connection.begin():
            saved = load_checkpoint(connection, stream)

        if minimum_interval and saved:
            last = datetime.fromisoformat(saved['recent'][0]['at'])
            age = (datetime.now(timezone.utc) - last).total_seconds()
            if age < 0:
                raise ValueError('clock regression')
            if age < minimum_interval:
                return dict(pages=0, checked=0, outcomes=[], errors=0, deferred=True,
                            next_after=saved['after'] or None, scan_complete=False)

        def step(cursor):
            nonlocal saved
            if connection.invalidated:
                raise RuntimeError('lock lost')
            with connection.begin():
                result = fetch(Page(connection), cursor)
                after = result['next_after']
                if after is not None and (not isinstance(after, str) or not after or
                                          len(after) > 64 or after == cursor):
                    raise ValueError('invalid checkpoint')
                updated = record(connection, stream, saved, result['next_after'], result)
            saved = updated
            return result

        result = scan(step, saved.get('after', ''), pages)
        if result.get('error') and not connection.invalidated:
            # Re-read authoritative state after an ambiguous commit.
            with connection.begin():
                current = load_checkpoint(connection, stream)
                result['next_after'] = current.get('after', '')
                record(connection, stream, current, result['next_after'],
                       dict(error=result['error'], errors=1, outcomes=[]))
        return result


ALERTS = {
    'invalid': 'تعذّر التحقق من سجل التقدم',
    'missing': 'لم يبدأ التشغيل',
    'stale': 'تأخر التشغيل',
    'clock': 'توقيت السجل متقدم',
    'incomplete': 'تجاوز المسح المهلة',
    'errors': 'أخطاء تنتظر مسحًا سليمًا',
    'unknown': 'يلزم إكمال مسح لتحديث سجل سابق',
}


def assess(state, now, stale_minutes, sweep_minutes):
    """No identifiers, cursor, raw exceptions or customer details in health output."""
    if not state:
        return {'alerts': ['missing']}
    alerts = []
    latest = state['recent'][0]
    age = (now - datetime.fromisoformat(latest['at'])).total_seconds()
    if age < 0:
        alerts.append('clock')
    elif age > stale_minutes * 60:
        alerts.append('stale')
    started = state.get('sweep_started')
    if 'last_sweep_errors' not in state:
        alerts.append('unknown')
    if started and (now - datetime.fromisoformat(started)).total_seconds() > sweep_minutes * 60:
        alerts.append('incomplete')
    if latest['errors'] or state.get('sweep_errors') or state.get('last_sweep_errors'):
        alerts.append('errors')
    return dict(alerts=alerts, last_page=latest['at'], last_complete=state.get('last_complete'),
                pages=state['pages'], sweeps=state['cycles'], pending=bool(state['after']),
                attempts=state.get('attempts', 0), receipts=state.get('receipts', 0))


def inspect_queue(rows, stream, now, stale_minutes, sweep_minutes):
    if stream not in rows:
        return {'alerts': ['missing']}
    try:
        saved = validate(rows[stream])
        for key in ('last_complete', 'sweep_started'):
            if saved.get(key) and datetime.fromisoformat(saved[key]).tzinfo is None:
                raise ValueError('timezone required')
        for key in ('attempts', 'receipts', 'sweep_errors', 'last_sweep_errors'):
            if type(saved.get(key, 0)) is not int or saved.get(key, 0) < 0:
                raise ValueError('invalid count')
        for event in saved['recent']:
            for item in event['outcomes']:
                if not isinstance(item, dict) or not all(isinstance(item.get(k), str) for k in ('ref', 'code')):
                    raise ValueError('invalid result')
        return assess(saved, now, stale_minutes, sweep_minutes)
    except (ValueError, TypeError, KeyError, OverflowError):
        return {'alerts': ['invalid']}


def read_states(engine):
    with engine.connect() as connection:
        return dict(connection.execute(select(states)).all())


def health(engine, mode, stale_minutes, sweep_minutes, report_dir=None):
    rows = read_states(engine)
    now = datetime.now(timezone.utc)
    queues = {q: inspect_queue(rows, q + '/' + mode, now, stale_minutes, sweep_minutes)
              for q in ('renewals', 'cancellations')}
    if report_dir is not None:
        publish_report(report_dir, render_dashboard(rows, now, stale_minutes, sweep_minutes))
    return dict(mode=mode, healthy=not any(q['alerts'] for q in queues.values()), queues=queues)


def publish_report(directory, html):
    """Replace a fixed private report only after a complete write."""
    path = Path(directory)
    if os.name != 'posix':
        raise ValueError('file reports require POSIX private directory modes')
    if not path.is_dir() or path.is_symlink() or path.stat().st_mode & 0o077:
        raise ValueError('private directory required')
    with tempfile.NamedTemporaryFile(dir=path, mode='w', encoding='utf-8', delete=False) as temp:
        try:
            temp.write(html)
            temp.flush()
            os.fsync(temp.fileno())
            temp.close()
            os.replace(temp.name, path / 'billing-health.html')
        finally:
            Path(temp.name).unlink(missing_ok=True)


def dashboard(engine, stale_minutes, sweep_minutes=120):
    return render_dashboard(read_states(engine), datetime.now(timezone.utc), stale_minutes, sweep_minutes)


def render_dashboard(rows, now, stale_minutes, sweep_minutes):
    template = Path(__file__).with_name('billing_dashboard.html').read_text(encoding='utf-8')
    parts = []
    for queue, title in [('renewals', 'التجديد'), ('cancellations', 'الإلغاء')]:
        for mode, label in [('preview', 'معاينة'), ('execute', 'تنفيذ')]:
            stream = queue + '/' + mode
            summary = inspect_queue(rows, stream, now, stale_minutes, sweep_minutes)
            alerts = summary['alerts']
            status = 'empty' if 'missing' in alerts else 'warn' if alerts else 'ok'
            parts.append(f'<section class="{status}" id="{queue}-{mode}">'
                         f'<header><h2>{title}</h2><span>{label}</span></header>')
            if status == 'empty':
                parts.append('<p>لم يُسجّل تشغيل</p></section>')
                continue
            for alert in alerts:
                parts.append('<strong>تنبيه · ' + ALERTS[alert] + '</strong>')
            if 'invalid' in alerts:
                parts.append('</section>')
                continue
            state = rows[stream]
            if not alerts:
                parts.append('<strong>لا تنبيهات حالية</strong>')
            parts.append('<ul>')
            for key, caption in [('pages', 'الصفحات'), ('sweeps', 'المسوح المكتملة'),
                                 ('attempts', 'نتائج الصفوف'), ('receipts', 'الإيصالات')]:
                parts.append(f"<li>{caption} <b>{summary[key]}</b></li>")
            parts.append('</ul>')
            parts.append(f"<p>مجموع الأخطاء {state['errors']} · " +
                         ('استئناف من المؤشر المحفوظ' if summary['pending'] else 'من البداية') + '</p>')
            parts.append(f"<p>آخر مسح مكتمل <bdi>{escape(summary['last_complete'] or '—')}</bdi></p>")
            parts.append('<details class="history"><summary>سجل الصفحات</summary>')
            for event in state['recent']:
                alert = '<strong>تنبيه · راجع الخطأ</strong>' if event['errors'] else ''
                parts.append(f"<details><summary>{alert}<bdi>{escape(event['at'])}</bdi><br>"
                             f"فحص {event['checked']} · أخطاء {event['errors']}</summary>")
                parts.append(escape(str(event.get('error') or '')))
                for item in event['outcomes']:
                    parts.append('<p>مرجع المحاولة <bdi>' + escape(item['ref']) + ' · ' +
                                 escape(item['code']) + '</bdi> · بصمة الإيصال <bdi>' +
                                 escape(str(item.get('receipt') or '—')) + '</bdi></p>')
                parts.append('</details>')
            parts.append('</details></section>')
    return template.replace('<!--UTC-->', now.strftime('%Y-%m-%d %H:%M:%S')).replace(
        '<!--QUEUES-->', ''.join(parts))
