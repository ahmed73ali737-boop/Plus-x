"""Bounded offline comparison of live SQLite values, never operating on a live DB."""
from collections import Counter
from contextlib import closing
import hashlib
import json
import sqlite3

SQLITE = b'SQLite format 3\0'
MAX_IMAGE = 16 << 20
MAX_TOTAL = 64 << 20
MAX_VALUES = 500_000


class Incomplete(Exception):
    pass


class DatabaseReview:
    def __init__(self, excluded):
        self.excluded = excluded
        self.reasons = Counter()
        self.images = self.total = self.values = self.matches = self.steps = 0

    def report(self):
        return dict(images=self.images, checked_values=self.values, reappeared_values=self.matches,
                    unresolved=dict(self.reasons))

    def _progress(self):
        self.steps += 1000
        return self.steps > 10_000_000

    def _compare(self, value):
        if self.values >= MAX_VALUES:
            raise Incomplete('value_limit')
        self.values += 1
        if isinstance(value, (str, bytes)):
            raw = value.encode('utf-8') if isinstance(value, str) else value
            self.matches += int(hashlib.sha256(raw).hexdigest() in self.excluded)

    def _value(self, value):
        self._compare(value)
        # Preserve duplicate keys and compare both keys and values of JSON objects.
        if isinstance(value, str) and value.lstrip().startswith(('{', '[')):
            try:
                parsed = json.loads(value, object_pairs_hook=list)
            except ValueError:
                self.reasons['unparsed_json'] += 1
                return
            todo = [parsed]
            while todo:
                part = todo.pop()
                if isinstance(part, (tuple, list)):
                    todo.extend(part)
                else:
                    self._compare(part)

    def inspect(self, data, size):
        if data.startswith(b'PGDMP'):
            self.reasons['postgres_restore_required'] += 1
            return
        if not data.startswith(SQLITE):
            return
        self.images += 1
        self.total += size
        if size > MAX_IMAGE or self.total > MAX_TOTAL or size != len(data):
            self.reasons['database_bytes_limit'] += 1
            return
        if data[18:20] != b'\x01\x01':
            self.reasons['sqlite_sidecar_or_format'] += 1
            return
        try:
            with closing(sqlite3.connect(':memory:')) as db:
                db.deserialize(bytes(data))
                db.execute('PRAGMA trusted_schema=OFF')
                db.execute('PRAGMA query_only=ON')
                db.execute('PRAGMA temp_store=MEMORY')
                db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1 << 20)
                db.set_progress_handler(self._progress, 1000)
                if sqlite3.sqlite_version_info < (3, 37, 0):
                    raise Incomplete('sqlite_version')
                tables = db.execute('PRAGMA main.table_list').fetchall()
                if len(tables) > 1000 or any(row[2] in ('virtual', 'shadow') for row in tables):
                    raise Incomplete('unsupported_tables')
                if db.execute('PRAGMA quick_check(1)').fetchone() != ('ok',):
                    raise Incomplete('database_integrity')
                for _, name, kind, *_ in tables:
                    if kind != 'table' or name.startswith('sqlite_'):
                        continue
                    quoted = '"' + name.replace('"', '""') + '"'
                    if any(col[6] for col in db.execute('PRAGMA main.table_xinfo('+quoted+')')):
                        raise Incomplete('generated_or_hidden_column')
                    for row in db.execute('SELECT * FROM main.' + quoted):
                        for value in row:
                            self._value(value)
        except Incomplete as error:
            self.reasons[str(error)] += 1
        except (sqlite3.Error, AttributeError, UnicodeError, RecursionError, ValueError, OverflowError):
            self.reasons['database_unreadable'] += 1
