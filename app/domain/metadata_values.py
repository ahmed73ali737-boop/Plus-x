"""Bounded, non-coercing metadata values. These values have no external effects."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import re
from urllib.parse import urlsplit

from app.domain.errors import Conflict, fail

IDENTIFIER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}')
FIELD_KEY = re.compile(r'[a-z][a-z0-9_]{0,47}')
DEFINITION_CODE = re.compile(r'[a-z][a-z0-9-]{0,63}')
DECIMAL = re.compile(r'[+-]?[0-9]{1,18}(?:\.[0-9]{1,6})?')
ROLES = ('owner', 'member', 'creator', 'assignee')
ACTIONS = ('read', 'create', 'update', 'transition', 'archive', 'assign', 'comment', 'export')
TYPES = ('text', 'long_text', 'integer', 'decimal', 'boolean', 'date', 'datetime',
         'email', 'phone', 'url', 'enum', 'multienum', 'reference')
TEXT_LIMITS = {'text': 1000, 'long_text': 16000, 'email': 254, 'phone': 32, 'url': 2048}
NUMBER_LIMIT = 10 ** 12
MAX_SCHEMA_BYTES = 65536


def fields(value, allowed, required=(), code='METADATA_INPUT_INVALID'):
    if type(value) is not dict or set(value) - set(allowed) or set(required) - set(value):
        fail(code)


def integer(value, low, high, code='METADATA_INPUT_INVALID'):
    if type(value) is not int or not low <= value <= high:
        fail(code)
    return value


def boolean(value, code='METADATA_INPUT_INVALID'):
    if type(value) is not bool:
        fail(code)
    return value


def text(value, maximum, required=False, code='METADATA_TEXT_INVALID'):
    if not isinstance(value, str):
        fail(code)
    value = value.strip()
    if (len(value) > maximum or any(ord(char) < 32 and char not in '\n\r\t' or 0xD800 <= ord(char) <= 0xDFFF for char in value)
            or required and not value):
        fail(code)
    return value


def bilingual(value, maximum=120, required=True):
    fields(value, ('ar', 'en'), ('ar', 'en'), 'METADATA_LABEL_INVALID')
    return {language: text(value[language], maximum, required, 'METADATA_LABEL_INVALID') for language in ('ar', 'en')}


def identifier(value):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        fail('METADATA_REFERENCE_INVALID')
    return value


def key(value):
    if (not isinstance(value, str) or not FIELD_KEY.fullmatch(value)
            or value in ('constructor', 'prototype', '__proto__')):
        fail('METADATA_KEY_INVALID')
    return value


def code(value):
    if not isinstance(value, str) or not DEFINITION_CODE.fullmatch(value):
        fail('METADATA_CODE_INVALID')
    return value


def role_list(value):
    if type(value) is not list or len(value) > len(ROLES) or any(type(role) is not str or role not in ROLES for role in value):
        fail('METADATA_ROLES_INVALID')
    if len(set(value)) != len(value):
        fail('METADATA_ROLES_INVALID')
    return [role for role in ROLES if role in value]


def request_key(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,79}', value):
        fail('METADATA_REQUEST_KEY_INVALID')
    return value


def revision(value):
    return integer(value, 1, 2147483646, 'METADATA_REVISION_INVALID')


def same_revision(row, expected):
    if row['revision'] != expected:
        fail('METADATA_REVISION_CONFLICT', Conflict)


def encoded(value):
    try:
        result = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
        result.encode('utf-8')
        return result
    except (TypeError, ValueError, RecursionError, UnicodeError):
        fail('METADATA_SCHEMA_INVALID')


def digest(value):
    return hashlib.sha256(encoded(value).encode('utf-8')).hexdigest()


def decimal(value):
    if not isinstance(value, str) or not DECIMAL.fullmatch(value.strip()):
        fail('METADATA_VALUE_INVALID')
    try:
        number = Decimal(value.strip())
    except InvalidOperation:
        fail('METADATA_VALUE_INVALID')
    if not number.is_finite() or abs(number) > NUMBER_LIMIT:
        fail('METADATA_VALUE_INVALID')
    result = format(number, 'f').rstrip('0').rstrip('.') if '.' in format(number, 'f') else format(number, 'f')
    return '0' if number == 0 else result


def present(value):
    return value is not None and value != '' and value != []


def _temporal(kind, value):
    try:
        if kind == 'date':
            if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
                fail('METADATA_VALUE_INVALID')
            return date.fromisoformat(value).isoformat()
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None or 'T' not in value:
            fail('METADATA_VALUE_INVALID')
        return parsed.astimezone(timezone.utc).isoformat(timespec='microseconds')
    except (ValueError, OverflowError):
        fail('METADATA_VALUE_INVALID')


def validate_value(field, value):
    """Normalize one supplied value. Required, visibility and references are use-case checks."""
    if type(field) is not dict:
        fail('METADATA_FIELD_INVALID')
    kind = field.get('type')
    if kind not in TYPES:
        fail('METADATA_FIELD_TYPE_INVALID')
    if value is None:
        return None
    if kind in ('enum', 'multienum') and type(field.get('options')) is not list:
        fail('METADATA_FIELD_INVALID')
    if kind == 'boolean':
        result = boolean(value, 'METADATA_VALUE_INVALID')
    elif kind == 'integer':
        result = integer(value, -NUMBER_LIMIT, NUMBER_LIMIT, 'METADATA_VALUE_INVALID')
    elif kind == 'decimal':
        result = decimal(value)
    elif kind == 'multienum':
        if type(value) is not list or len(value) > 64 or any(type(item) is not str for item in value) or len(value) != len(set(value)):
            fail('METADATA_VALUE_INVALID')
        choices = [item['value'] for item in field['options']]
        if any(item not in choices for item in value):
            fail('METADATA_VALUE_INVALID')
        result = [item for item in choices if item in value] or None
    else:
        result = text(value, field.get('max_length', TEXT_LIMITS.get(kind, 64)), code='METADATA_VALUE_INVALID')
        if not result:
            return None
        if kind in ('date', 'datetime'):
            result = _temporal(kind, result)
        elif kind == 'email':
            if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', result):
                fail('METADATA_VALUE_INVALID')
            result = result.lower()
        elif kind == 'phone':
            if not re.fullmatch(r'\+?[0-9][0-9 ()-]{4,30}', result):
                fail('METADATA_VALUE_INVALID')
        elif kind == 'url':
            try:
                target = urlsplit(result)
                if (target.scheme != 'https' or not target.hostname or target.username or target.password
                        or any(char.isspace() for char in result)):
                    fail('METADATA_VALUE_INVALID')
                target.port
            except ValueError:
                fail('METADATA_VALUE_INVALID')
        elif kind == 'enum' and result not in {item['value'] for item in field['options']}:
            fail('METADATA_VALUE_INVALID')
        elif kind == 'reference':
            result = identifier(result)
    if result is not None and kind in ('integer', 'decimal', 'date', 'datetime'):
        comparable = Decimal(result) if kind == 'decimal' else result
        for name, too_far in (('min', lambda a, b: a < b), ('max', lambda a, b: a > b)):
            if name in field:
                bound = Decimal(field[name]) if kind == 'decimal' else field[name]
                if too_far(comparable, bound):
                    fail('METADATA_VALUE_INVALID')
    return result


def roles_allow(roles, ctx, record=None):
    # A current owner is the local governor. Other roles never grant membership.
    if ctx.get('owner'):
        return True
    if not ctx.get('membership_stamp') or not ctx.get('actor_id'):
        return False
    identity = ctx['actor_id']
    return ('member' in roles or bool(record and 'creator' in roles and record.get('creator_id') == identity)
            or bool(record and 'assignee' in roles and record.get('assignee_id') == identity))
