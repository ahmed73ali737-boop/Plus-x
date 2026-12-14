"""Bounded record rules. Schema types, roles and conditions belong to Layer A.

Stored values remain pinned to the creating schema. Live field policy can only
restrict that projection; it cannot reinterpret or silently migrate old values.
"""
from copy import deepcopy
from datetime import datetime
import hashlib
import json
import re

from app.domain.errors import Conflict, Forbidden, InvalidInput
from app.domain.metadata_definitions import (
    condition_fields, evaluate_condition, roles_allow, validate_value,
)

MAX_RECORDS = 5000
MAX_VALUES_BYTES = 65536
MAX_COMMENT = 2000
MAX_CONTRIBUTORS = 128
MAX_CHOICES = 200
MAX_EXPORT_ROWS = 2000
MAX_EXPORT_BYTES = 4 * 1024 * 1024
ID = re.compile(r'[A-Za-z0-9_-]{1,64}')
KEY = re.compile(r'[A-Za-z0-9_-]{1,96}')


def identifier(value, *, nullable=False):
    if nullable and value in (None, ''):
        return None
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise InvalidInput('METADATA_REFERENCE_INVALID')
    return value


def command(body, *, allowed, required=(), revision=True):
    required = set(required) | {'request_key'} | ({'revision'} if revision else set())
    allowed = set(allowed) | required
    if not isinstance(body, dict) or not required <= set(body) or set(body) - allowed:
        raise InvalidInput('METADATA_COMMAND_FIELDS')
    key = body['request_key']
    if not isinstance(key, str) or not KEY.fullmatch(key):
        raise InvalidInput('METADATA_REQUEST_KEY')
    if revision and (type(body['revision']) is not int or not 1 <= body['revision'] <= 2147483646):
        raise InvalidInput('METADATA_REVISION')
    bounded(body, MAX_VALUES_BYTES + 8192)
    return key


def bounded(value, maximum=MAX_VALUES_BYTES):
    try:
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(',', ':'), allow_nan=False).encode('utf-8')
    except (ValueError, TypeError, RecursionError):
        raise InvalidInput('METADATA_VALUES_INVALID') from None
    if len(encoded) > maximum:
        raise InvalidInput('METADATA_VALUES_TOO_LARGE')
    return encoded


def digest(value):
    return hashlib.sha256(bounded(value, 262144)).hexdigest()


def fingerprint(action, ident, body):
    return digest({'action': action, 'record_id': ident,
                   'body': {key: value for key, value in body.items() if key != 'request_key'}})


def same_receipt(receipt, expected):
    if receipt and receipt['fingerprint'] != expected:
        raise Conflict('METADATA_IDEMPOTENCY_CONFLICT')


def expected_revision(record, revision):
    if record['revision'] != revision:
        raise Conflict('METADATA_RECORD_CHANGED')


def note(value, *, required=False):
    if value is None and not required:
        return ''
    if not isinstance(value, str) or len(value) > MAX_COMMENT:
        raise InvalidInput('METADATA_NOTE_INVALID')
    value = value.strip()
    if required and not value:
        raise InvalidInput('METADATA_REASON_REQUIRED')
    if any(ord(char) < 32 and char not in '\n\t\r' for char in value):
        raise InvalidInput('METADATA_NOTE_INVALID')
    return value


def maps(schema):
    return {field['key']: field for field in schema['fields']}


def state(schema, key):
    return next((row for row in schema['states'] if row['key'] == key), None)


def initial(schema):
    return next(row['key'] for row in schema['states'] if row['initial'])


def transition(schema, key):
    return next((row for row in schema['transitions'] if row['key'] == key), None)


def role_fields(schema, live, ctx, record):
    """Drop dependent descriptors when their condition operands are private."""
    pinned, current = maps(schema), maps(live)
    authority_record = record.get('_access_record', record)
    readable = {key for key, field in pinned.items() if key in current
                and roles_allow(field['read_roles'], ctx, authority_record)
                and roles_allow(current[key]['read_roles'], ctx, authority_record)}
    while True:
        safe = {key for key in readable if (
            condition_fields(pinned[key].get('visible_when'))
            | condition_fields(current[key].get('visible_when'))
            | condition_fields(pinned[key].get('required_when'))) <= readable}
        if safe == readable:
            break
        readable = safe
    writable = {key for key in readable if roles_allow(pinned[key]['write_roles'], ctx, authority_record)
                and roles_allow(current[key]['write_roles'], ctx, authority_record)}
    return readable, writable


def visible_fields(schema, live, ctx, record, values=None):
    values = record.get('values', {}) if values is None else values
    pinned, current = maps(schema), maps(live)
    readable, writable = role_fields(schema, live, ctx, record)
    cache, visiting = {}, set()

    def visible(key):
        if key in cache:
            return cache[key]
        if key not in readable or key in visiting:
            return False
        visiting.add(key)
        conditions = (pinned[key].get('visible_when'), current[key].get('visible_when'))
        dependencies = set().union(*(condition_fields(item) for item in conditions))
        dependencies |= condition_fields(pinned[key].get('required_when')) - {key}
        result = all(visible(dep) for dep in dependencies)
        if result:
            safe_values = {name: values[name] for name in readable if name in values}
            result = all(evaluate_condition(item, safe_values) for item in conditions)
        visiting.remove(key)
        cache[key] = result
        return result

    return {key for key in readable if visible(key)}, writable


def _combined(left, right):
    if not left:
        return deepcopy(right)
    if not right or right == left:
        return deepcopy(left)
    return {'all': [deepcopy(left), deepcopy(right)]}


def schema_projection(schema, live, ctx, record):
    readable, writable = role_fields(schema, live, ctx, record)
    visible, _ = visible_fields(schema, live, ctx, record)
    current = maps(live)
    values = {key: value for key, value in record.get('values', {}).items() if key in visible}
    fields = []
    for field in schema['fields']:
        key = field['key']
        if key not in readable:
            continue
        item = deepcopy(field)
        item['visible_when'] = _combined(field.get('visible_when'), current[key].get('visible_when'))
        item['visible'] = key in visible
        item['writable'] = key in writable
        condition = field.get('required_when')
        item['required_now'] = bool(item['visible'] and (field.get('required') or
            (condition is not None and evaluate_condition(condition, values))))
        if not item['visible'] or not item['writable']:
            item.pop('default', None)
        fields.append(item)
    used_sections = {field.get('section') for field in fields}
    # Transitions/access/defaults outside visible descriptors are not a record form.
    return {'schema_version': schema['schema_version'], 'code': schema['code'],
            'family': schema['family'], 'label': deepcopy(schema['label']),
            'description': deepcopy(schema.get('description', {})),
            'title_field': schema['title_field'] if schema['title_field'] in readable else None,
            'numbering': deepcopy(schema['numbering']), 'fields': fields,
            'sections': [deepcopy(row) for row in schema.get('sections', []) if row['key'] in used_sections],
            'list_columns': [key for key in schema.get('list_columns', []) if key in readable],
            'states': deepcopy(schema['states'])}


def validate_patch(schema, live, ctx, record, supplied, *, creating=False):
    if not isinstance(supplied, dict) or len(supplied) > 64:
        raise InvalidInput('METADATA_VALUES_INVALID')
    fields = maps(schema)
    _readable, writable = role_fields(schema, live, ctx, record)
    if set(supplied) - writable:
        raise Forbidden('METADATA_FIELD_NOT_WRITABLE')
    values = deepcopy(record.get('values', {}))
    defaults = set()
    if creating:
        for key in writable - set(supplied):
            if 'default' in fields[key]:
                values[key] = validate_value(fields[key], fields[key]['default'])
                defaults.add(key)
    for key, value in supplied.items():
        normalized = validate_value(fields[key], value)
        if normalized is None:
            values.pop(key, None)
        else:
            values[key] = normalized
    visible, _ = visible_fields(schema, live, ctx, record, values)
    if set(supplied) - visible:
        raise Forbidden('METADATA_FIELD_HIDDEN')
    for key in defaults - visible:
        values.pop(key, None)
    visible, _ = visible_fields(schema, live, ctx, record, values)
    for key in visible:
        field = fields[key]
        condition = field.get('required_when')
        safe_values = {name: value for name, value in values.items() if name in visible}
        required = field.get('required') or (condition is not None and evaluate_condition(condition, safe_values))
        if required and absent(values.get(key)):
            raise InvalidInput('METADATA_REQUIRED_VALUE')
    bounded(values)
    return values


def absent(value):
    return value is None or value == '' or value == []


def display_number(schema, number):
    return schema['numbering']['prefix'] + str(number).zfill(schema['numbering']['pad'])


def public_record(record, schema, live, ctx):
    visible, _ = visible_fields(schema, live, ctx, record)
    if record.get('_access_record') is not None:
        current_visible, _ = visible_fields(schema, live, ctx, record['_access_record'])
        visible &= current_visible
    values = {key: deepcopy(value) for key, value in record['values'].items() if key in visible}
    number = display_number(schema, record['number'])
    title = values.get(schema['title_field'])
    title = str(title)[:200] if title is not None and not isinstance(title, (list, dict)) else number
    result = {key: record[key] for key in (
        'id', 'tenant_id', 'definition_id', 'definition_version', 'number', 'state', 'revision',
        'creator_id', 'assignee_id', 'created_at', 'updated_at')}
    result.update(display_number=number, title=title, values=values, archived=bool(record['archived']),
                  redacted_fields=sorted(set(record['values']) - visible))
    return result


def contributors(record, actor_id):
    result = sorted(set(record.get('contributors', [])) | {actor_id})
    if len(result) > MAX_CONTRIBUTORS:
        raise Conflict('METADATA_CONTRIBUTOR_LIMIT')
    return result


def independent(record, actor_id, proposer=None):
    return actor_id not in (set(record.get('contributors', [])) | {record['creator_id'], proposer})


def due(value, at):
    return datetime.fromisoformat(value.replace('Z', '+00:00')) <= datetime.fromisoformat(at.replace('Z', '+00:00'))


def csv_cell(value):
    if value is None:
        return ''
    text = json.dumps(value, ensure_ascii=False, separators=(',', ':')) if isinstance(value, (list, dict)) else str(value)
    # Spreadsheet software may ignore leading whitespace/control characters.
    if text.lstrip(' \t\r\n').startswith(('=', '+', '-', '@')) or text.startswith(('\t', '\r', '\n')):
        text = "'" + text
    return text
