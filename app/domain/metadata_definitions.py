"""Schema-v1 metadata configuration, with explicit technical and privacy bounds."""
from __future__ import annotations

from decimal import Decimal
import re

from app.domain.errors import fail
from app.domain import metadata_values as values
from app.domain import metadata_conditions as conditions
from app.domain.metadata_values import validate_value, roles_allow
from app.domain.metadata_conditions import evaluate_condition, condition_fields

FAMILIES = ('party', 'product', 'request', 'order', 'operation', 'asset', 'document', 'custom')
SCHEMA_VERSION = 1
MAX_FIELDS = 64
MAX_STATES = 16
MAX_TRANSITIONS = 32
MAX_OPTIONS = 64
MAX_SECTIONS = 16
MAX_COLUMNS = 12
MAX_DEFINITIONS = 128
MAX_VERSIONS = 256
MAX_CONTRIBUTORS = 64
MAX_SCHEMA_BYTES = values.MAX_SCHEMA_BYTES
DEFINITION_STATES = ('draft', 'submitted', 'published', 'rejected', 'archived')
EMPTY_LABEL = {'ar': '', 'en': ''}


def schema_digest(schema):
    return values.digest(schema)


def _items(value, maximum, minimum=0):
    if type(value) is not list or not minimum <= len(value) <= maximum:
        fail('METADATA_SCHEMA_LIMIT')
    return value


def _distinct(items, field='key'):
    identifiers = [item[field] for item in items]
    if len(identifiers) != len(set(identifiers)):
        fail('METADATA_DUPLICATE_KEY')
    return {item[field]: item for item in items}


def _field(raw):
    values.fields(raw, ('key', 'label', 'help', 'type', 'required', 'default', 'min', 'max', 'max_length',
                       'options', 'reference', 'section', 'read_roles', 'write_roles', 'visible_when', 'required_when'),
                  ('key', 'label', 'type'), 'METADATA_FIELD_INVALID')
    kind = raw['type']
    if type(kind) is not str or kind not in values.TYPES:
        fail('METADATA_FIELD_TYPE_INVALID')
    if raw.get('section') is not None and not isinstance(raw['section'], str):
        fail('METADATA_SECTION_INVALID')
    field = {'key': values.key(raw['key']), 'label': values.bilingual(raw['label']),
             'help': values.bilingual(raw.get('help', EMPTY_LABEL), 1000, False), 'type': kind,
             'required': values.boolean(raw.get('required', False)),
             'section': values.key(raw['section']) if raw.get('section') else None,
             'read_roles': values.role_list(raw.get('read_roles', ['owner'])),
             'write_roles': values.role_list(raw.get('write_roles', ['owner'])),
             'visible_when': raw.get('visible_when'), 'required_when': raw.get('required_when')}
    if kind in values.TEXT_LIMITS:
        default = 4000 if kind == 'long_text' else 160 if kind == 'text' else values.TEXT_LIMITS[kind]
        field['max_length'] = values.integer(raw.get('max_length', default), 1, values.TEXT_LIMITS[kind])
    elif 'max_length' in raw:
        fail('METADATA_FIELD_INVALID')
    if kind in ('enum', 'multienum'):
        options = []
        for option in _items(raw.get('options'), MAX_OPTIONS, 1):
            values.fields(option, ('value', 'label'), ('value', 'label'), 'METADATA_OPTION_INVALID')
            options.append({'value': values.identifier(option['value']), 'label': values.bilingual(option['label'])})
        _distinct(options, 'value')
        field['options'] = options
    elif 'options' in raw:
        fail('METADATA_FIELD_INVALID')
    if kind == 'reference':
        reference = raw.get('reference')
        values.fields(reference, ('kind', 'definition_id'), ('kind',), 'METADATA_REFERENCE_INVALID')
        if reference['kind'] not in ('record', 'member', 'site'):
            fail('METADATA_REFERENCE_INVALID')
        field['reference'] = {'kind': reference['kind']}
        if reference['kind'] == 'record':
            field['reference']['definition_id'] = values.identifier(reference.get('definition_id'))
        elif 'definition_id' in reference:
            fail('METADATA_REFERENCE_INVALID')
    elif 'reference' in raw:
        fail('METADATA_FIELD_INVALID')
    for bound in ('min', 'max'):
        if bound in raw:
            if kind not in ('integer', 'decimal', 'date', 'datetime') or raw[bound] is None:
                fail('METADATA_FIELD_INVALID')
            field[bound] = validate_value({'type': kind}, raw[bound])
            if field[bound] is None:
                fail('METADATA_FIELD_INVALID')
    if 'min' in field and 'max' in field:
        low, high = field['min'], field['max']
        if (Decimal(low) > Decimal(high) if kind == 'decimal' else low > high):
            fail('METADATA_FIELD_INVALID')
    if 'default' in raw:
        field['default'] = validate_value(field, raw['default'])
    return field


def _state(raw):
    values.fields(raw, ('key', 'label', 'initial', 'terminal', 'editable'), ('key', 'label'), 'METADATA_STATE_INVALID')
    terminal = values.boolean(raw.get('terminal', False))
    editable = values.boolean(raw.get('editable', not terminal))
    if terminal and editable:
        fail('METADATA_STATE_INVALID')
    return {'key': values.key(raw['key']), 'label': values.bilingual(raw['label']),
            'initial': values.boolean(raw.get('initial', False)), 'terminal': terminal, 'editable': editable}


def _transition(raw, fields, states):
    values.fields(raw, ('key', 'label', 'from', 'to', 'roles', 'require_reason', 'required_fields', 'guards',
                       'requires_approval', 'approver_roles', 'approval_hours', 'set_values'),
                  ('key', 'label', 'from', 'to'), 'METADATA_TRANSITION_INVALID')
    sources = [values.key(item) for item in _items(raw['from'], MAX_STATES, 1)]
    target = values.key(raw['to'])
    if len(sources) != len(set(sources)) or any(item not in states for item in sources) or target not in states:
        fail('METADATA_TRANSITION_INVALID')
    required = [values.key(item) for item in _items(raw.get('required_fields', []), MAX_FIELDS)]
    if len(required) != len(set(required)) or any(item not in fields for item in required):
        fail('METADATA_TRANSITION_INVALID')
    approving = values.boolean(raw.get('requires_approval', False))
    approvers = values.role_list(raw.get('approver_roles', ['owner']))
    if approving and not approvers:
        fail('METADATA_TRANSITION_INVALID')
    changes = raw.get('set_values', {})
    values.fields(changes, fields, code='METADATA_TRANSITION_INVALID')
    return {'key': values.key(raw['key']), 'label': values.bilingual(raw['label']),
            'from': sources, 'to': target, 'roles': values.role_list(raw.get('roles', ['owner'])),
            'require_reason': values.boolean(raw.get('require_reason', False)),
            'required_fields': required, 'guards': conditions.normalize(raw.get('guards'), fields),
            'requires_approval': approving, 'approver_roles': approvers,
            'approval_hours': values.integer(raw.get('approval_hours', 24), 1, 168),
            'set_values': {name: validate_value(fields[name], value) for name, value in changes.items()}}


def _dependencies(fields):
    graph = {key: condition_fields(field['visible_when']) | condition_fields(field['required_when'])
             for key, field in fields.items()}
    visiting, visited = set(), set()

    def visit(key):
        if key in visiting:
            fail('METADATA_CONDITION_CYCLE')
        if key in visited:
            return
        visiting.add(key)
        for parent in graph[key]:
            visit(parent)
        visiting.remove(key)
        visited.add(key)

    for key in graph:
        visit(key)


def validate_schema(schema):
    # Bound the raw document before walking even a malformed condition tree.
    if len(values.encoded(schema).encode('utf-8')) > MAX_SCHEMA_BYTES:
        fail('METADATA_SCHEMA_LIMIT')
    values.fields(schema, ('schema_version', 'code', 'family', 'label', 'description', 'title_field', 'fields',
                          'sections', 'list_columns', 'numbering', 'states', 'transitions', 'access'),
                  ('schema_version', 'code', 'family', 'label', 'title_field', 'fields', 'states'), 'METADATA_SCHEMA_INVALID')
    if type(schema['schema_version']) is not int or schema['schema_version'] != SCHEMA_VERSION or schema['family'] not in FAMILIES:
        fail('METADATA_SCHEMA_INVALID')
    sections = []
    for section in _items(schema.get('sections', []), MAX_SECTIONS):
        values.fields(section, ('key', 'label'), ('key', 'label'), 'METADATA_SECTION_INVALID')
        sections.append({'key': values.key(section['key']), 'label': values.bilingual(section['label'])})
    section_map = _distinct(sections)
    normalized_fields = [_field(item) for item in _items(schema['fields'], MAX_FIELDS, 1)]
    field_map = _distinct(normalized_fields)
    for field in normalized_fields:
        if field['section'] is not None and field['section'] not in section_map:
            fail('METADATA_SECTION_INVALID')
        field['visible_when'] = conditions.normalize(field['visible_when'], field_map)
        field['required_when'] = conditions.normalize(field['required_when'], field_map)
    _dependencies(field_map)
    title = field_map.get(values.key(schema['title_field']))
    if title is None or title['type'] != 'text' or not title['required'] or title['visible_when'] is not None:
        fail('METADATA_TITLE_FIELD_INVALID')
    states = [_state(item) for item in _items(schema['states'], MAX_STATES, 1)]
    state_map = _distinct(states)
    if sum(item['initial'] for item in states) != 1:
        fail('METADATA_INITIAL_STATE_INVALID')
    transitions = [_transition(item, field_map, state_map) for item in _items(schema.get('transitions', []), MAX_TRANSITIONS)]
    _distinct(transitions)
    columns = [values.key(item) for item in _items(schema.get('list_columns', [title['key']]), MAX_COLUMNS)]
    if len(columns) != len(set(columns)) or any(item not in field_map for item in columns):
        fail('METADATA_COLUMNS_INVALID')
    numbering = schema.get('numbering', {'prefix': '', 'pad': 6})
    values.fields(numbering, ('prefix', 'pad'), ('prefix', 'pad'), 'METADATA_NUMBERING_INVALID')
    if not isinstance(numbering['prefix'], str) or not re.fullmatch(r'[A-Za-z0-9_-]{0,16}', numbering['prefix']):
        fail('METADATA_NUMBERING_INVALID')
    access = schema.get('access', {})
    values.fields(access, values.ACTIONS, code='METADATA_ROLES_INVALID')
    result = {'schema_version': SCHEMA_VERSION, 'code': values.code(schema['code']), 'family': schema['family'],
              'label': values.bilingual(schema['label']),
              'description': values.bilingual(schema.get('description', EMPTY_LABEL), 2000, False),
              'title_field': title['key'], 'fields': normalized_fields, 'sections': sections, 'list_columns': columns,
              'numbering': {'prefix': numbering['prefix'], 'pad': values.integer(numbering['pad'], 1, 12)},
              'states': states, 'transitions': transitions,
              'access': {action: values.role_list(access.get(action, ['owner'])) for action in values.ACTIONS}}
    if len(values.encoded(result).encode('utf-8')) > MAX_SCHEMA_BYTES:
        fail('METADATA_SCHEMA_LIMIT')
    return result


def portable_schema(schema):
    """JSON Schema-style descriptor; workflow metadata remains under x-metadata."""
    properties, required = {}, []
    for field in schema['fields']:
        kind = field['type']
        target = {'title': field['label']['ar'], 'description': field['help']['ar'],
                  'x-label': field['label'], 'x-read-roles': field['read_roles'],
                  'x-write-roles': field['write_roles'], 'x-visible-when': field['visible_when'],
                  'x-required-when': field['required_when']}
        target['type'] = {'integer': 'integer', 'boolean': 'boolean', 'multienum': 'array'}.get(kind, 'string')
        if kind == 'decimal':
            target.update(pattern=r'^-?(?:0|[1-9][0-9]*)(?:\.[0-9]{1,6})?$', **{'x-decimal': True})
        if kind in ('date', 'datetime', 'email', 'url'):
            target['format'] = {'datetime': 'date-time', 'url': 'uri'}.get(kind, kind)
        if 'max_length' in field:
            target['maxLength'] = field['max_length']
        if kind == 'enum':
            target['enum'] = [item['value'] for item in field['options']]
        if kind == 'multienum':
            target.update(items={'type': 'string', 'enum': [item['value'] for item in field['options']]},
                          uniqueItems=True, maxItems=MAX_OPTIONS)
        if kind == 'reference':
            target['x-reference'] = field['reference']
        for source, output in (('min', 'minimum'), ('max', 'maximum')):
            if source in field:
                target[output if kind == 'integer' else 'x-' + source] = field[source]
        if 'default' in field:
            target['default'] = field['default']
        properties[field['key']] = target
        if field['required']:
            required.append(field['key'])
    return {'type': 'object', 'additionalProperties': False, 'properties': properties, 'required': required,
            'x-metadata': {key: schema[key] for key in ('schema_version', 'code', 'family', 'label', 'description',
                          'title_field', 'sections', 'list_columns', 'numbering', 'states', 'transitions', 'access')},
            'x-runtime-validation-required': True, 'x-effects': 'local_business_records_only'}
