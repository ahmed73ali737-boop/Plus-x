"""A small typed condition tree, without expressions, interpolation or execution."""
from decimal import Decimal

from app.domain.errors import fail
from app.domain import metadata_values as values

OPERATORS = ('eq', 'ne', 'in', 'not_in', 'present', 'absent', 'gt', 'gte', 'lt', 'lte', 'contains')
MAX_DEPTH = 4
MAX_NODES = 32


def normalize(condition, fields):
    if condition is None:
        return None
    visited = [0]

    def walk(node, depth):
        visited[0] += 1
        if depth > MAX_DEPTH or visited[0] > MAX_NODES or type(node) is not dict:
            fail('METADATA_CONDITION_INVALID')
        for branch in ('all', 'any'):
            if branch in node:
                values.fields(node, (branch,), (branch,), 'METADATA_CONDITION_INVALID')
                items = node[branch]
                if type(items) is not list or not 1 <= len(items) <= MAX_NODES:
                    fail('METADATA_CONDITION_INVALID')
                return {branch: [walk(item, depth + 1) for item in items]}
        if 'not' in node:
            values.fields(node, ('not',), ('not',), 'METADATA_CONDITION_INVALID')
            return {'not': walk(node['not'], depth + 1)}
        values.fields(node, ('field', 'op', 'value'), ('field', 'op'), 'METADATA_CONDITION_INVALID')
        field = fields.get(values.key(node['field']))
        if field is None or type(node['op']) is not str or node['op'] not in OPERATORS:
            fail('METADATA_CONDITION_INVALID')
        result = {'field': field['key'], 'op': node['op']}
        operation = node['op']
        if operation in ('present', 'absent'):
            if node.get('value') is not None:
                fail('METADATA_CONDITION_INVALID')
            return result
        if 'value' not in node or node['value'] is None:
            fail('METADATA_CONDITION_INVALID')
        if operation in ('gt', 'gte', 'lt', 'lte') and field['type'] not in ('integer', 'decimal', 'date', 'datetime'):
            fail('METADATA_CONDITION_INVALID')
        if operation == 'contains':
            if field['type'] == 'multienum':
                value = values.validate_value({**field, 'type': 'enum'}, node['value'])
            elif field['type'] in ('text', 'long_text'):
                value = values.validate_value(field, node['value'])
            else:
                fail('METADATA_CONDITION_INVALID')
        elif operation in ('in', 'not_in'):
            if field['type'] == 'multienum' or type(node['value']) is not list or not 1 <= len(node['value']) <= 64:
                fail('METADATA_CONDITION_INVALID')
            value = [values.validate_value(field, item) for item in node['value']]
            if any(item is None for item in value) or len({values.encoded(item) for item in value}) != len(value):
                fail('METADATA_CONDITION_INVALID')
        else:
            value = values.validate_value(field, node['value'])
        if value is None:
            fail('METADATA_CONDITION_INVALID')
        return {**result, 'value': value}

    return walk(condition, 1)


def condition_fields(condition):
    """Dependency IDs for caller-side visibility checks; values are never inferred."""
    result, remaining = set(), [condition]
    count = 0
    while remaining:
        node = remaining.pop()
        if node is None:
            continue
        count += 1
        if count > MAX_NODES or type(node) is not dict:
            fail('METADATA_CONDITION_INVALID')
        if 'field' in node:
            result.add(values.key(node['field']))
        elif 'not' in node:
            remaining.append(node['not'])
        else:
            for branch in ('all', 'any'):
                if branch in node:
                    remaining.extend(node[branch])
    return frozenset(result)


def evaluate_condition(condition, data):
    """Evaluate a validated tree using only the caller-authorized value projection."""
    if condition is None:
        return True
    visits = [0]

    def equal(left, right):
        return type(left) is type(right) and left == right

    def evaluate(node, depth):
        visits[0] += 1
        if depth > MAX_DEPTH or visits[0] > MAX_NODES or type(node) is not dict:
            fail('METADATA_CONDITION_INVALID')
        if 'all' in node:
            return all([evaluate(child, depth + 1) for child in node['all']])
        if 'any' in node:
            return any([evaluate(child, depth + 1) for child in node['any']])
        if 'not' in node:
            return not evaluate(node['not'], depth + 1)
        operation, left, right = node.get('op'), data.get(node.get('field')), node.get('value')
        if operation == 'present':
            return values.present(left)
        if operation == 'absent':
            return not values.present(left)
        # Missing input cannot satisfy a comparison, including != and not_in.
        if not values.present(left):
            return False
        if operation in ('eq', 'ne'):
            return equal(left, right) if operation == 'eq' else not equal(left, right)
        if operation in ('in', 'not_in'):
            found = any(equal(left, option) for option in right)
            return found if operation == 'in' else not found
        if operation == 'contains':
            return (any(equal(item, right) for item in left) if type(left) is list
                    else type(left) is str and type(right) is str and right in left)
        if operation in ('gt', 'gte', 'lt', 'lte'):
            if type(left) is not type(right):
                return False
            if type(left) is str and values.DECIMAL.fullmatch(left) and values.DECIMAL.fullmatch(right):
                left, right = Decimal(left), Decimal(right)
            return {'gt': lambda: left > right, 'gte': lambda: left >= right,
                    'lt': lambda: left < right, 'lte': lambda: left <= right}[operation]()
        fail('METADATA_CONDITION_INVALID')

    return evaluate(condition, 1)
