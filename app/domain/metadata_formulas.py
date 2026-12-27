"""Safe declarative computed field formulas and business aggregates.

Uses ast.parse(mode='eval') with a strict node/function whitelist and exact
Decimal arithmetic. Never calls eval() or exec().
"""
from __future__ import annotations

import ast
from decimal import Decimal, DivisionByZero, InvalidOperation, ROUND_HALF_UP
import re

from app.domain.errors import fail

MAX_EXPRESSION_LEN = 400
MAX_AST_DEPTH = 12
MAX_COMPUTED_FIELDS = 24
FIELD_KEY_RE = re.compile(r'^[a-z][a-z0-9_]{0,47}$')
SAFE_FUNCS = frozenset({'round', 'abs', 'min', 'max', 'coalesce'})
UNIT_RE = re.compile(r'^[A-Za-z0-9_%/. \-\u0600-\u06FF]{0,32}$')


def _check_depth(node: ast.AST, depth: int = 0) -> None:
    if depth > MAX_AST_DEPTH:
        fail('METADATA_FORMULA_INVALID')
    for child in ast.iter_child_nodes(node):
        _check_depth(child, depth + 1)


def parse_formula(expression: str) -> tuple[ast.Expression, set[str]]:
    """Parse and validate a safe arithmetic expression; return (tree, referenced_field_keys)."""
    if not isinstance(expression, str):
        fail('METADATA_FORMULA_INVALID')
    expr = expression.strip()
    if not expr or len(expr) > MAX_EXPRESSION_LEN:
        fail('METADATA_FORMULA_INVALID')
    try:
        tree = ast.parse(expr, mode='eval')
    except SyntaxError:
        fail('METADATA_FORMULA_INVALID')
    _check_depth(tree)
    refs: set[str] = set()

    def walk(node: ast.AST) -> None:
        if isinstance(node, ast.Expression):
            walk(node.body)
        elif isinstance(node, ast.Constant):
            if type(node.value) not in (int, float) or isinstance(node.value, bool):
                fail('METADATA_FORMULA_INVALID')
        elif isinstance(node, ast.Name):
            if not FIELD_KEY_RE.fullmatch(node.id) or node.id in SAFE_FUNCS:
                fail('METADATA_FORMULA_INVALID')
            refs.add(node.id)
        elif isinstance(node, ast.UnaryOp):
            if not isinstance(node.op, (ast.UAdd, ast.USub)):
                fail('METADATA_FORMULA_INVALID')
            walk(node.operand)
        elif isinstance(node, ast.BinOp):
            if not isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
                fail('METADATA_FORMULA_INVALID')
            walk(node.left)
            walk(node.right)
        elif isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in SAFE_FUNCS or node.keywords:
                fail('METADATA_FORMULA_INVALID')
            fn = node.func.id
            if fn == 'abs' and len(node.args) != 1:
                fail('METADATA_FORMULA_INVALID')
            if fn == 'round' and len(node.args) not in (1, 2):
                fail('METADATA_FORMULA_INVALID')
            if fn in ('min', 'max', 'coalesce') and not (1 <= len(node.args) <= 8):
                fail('METADATA_FORMULA_INVALID')
            for arg in node.args:
                walk(arg)
        else:
            fail('METADATA_FORMULA_INVALID')

    walk(tree)
    return tree, refs


def _to_decimal(value) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        d = Decimal(str(value))
        return d if d.is_finite() else None
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        try:
            d = Decimal(raw)
        except InvalidOperation:
            return None
        return d if d.is_finite() else None
    return None


def format_decimal(value: Decimal, precision: int = 2) -> str:
    q = Decimal(1) if precision == 0 else Decimal('1.' + '0' * precision)
    quantized = value.quantize(q, rounding=ROUND_HALF_UP)
    text = format(quantized, 'f')
    if '.' in text:
        text = text.rstrip('0').rstrip('.')
    return '0' if text in ('-0', '') else text


def evaluate_formula(expression: str, values: dict, *, precision: int = 2) -> str | None:
    """Evaluate a validated formula over numeric values; return formatted Decimal string or None."""
    tree, _ = parse_formula(expression)

    def eval_node(node: ast.AST) -> Decimal | None:
        if isinstance(node, ast.Expression):
            return eval_node(node.body)
        if isinstance(node, ast.Constant):
            return _to_decimal(node.value)
        if isinstance(node, ast.Name):
            return _to_decimal(values.get(node.id))
        if isinstance(node, ast.UnaryOp):
            operand = eval_node(node.operand)
            if operand is None:
                return None
            return operand if isinstance(node.op, ast.UAdd) else -operand
        if isinstance(node, ast.BinOp):
            left = eval_node(node.left)
            right = eval_node(node.right)
            if left is None or right is None:
                return None
            try:
                if isinstance(node.op, ast.Add):
                    res = left + right
                elif isinstance(node.op, ast.Sub):
                    res = left - right
                elif isinstance(node.op, ast.Mult):
                    res = left * right
                elif isinstance(node.op, ast.Div):
                    if right == 0:
                        return None
                    res = left / right
                else:
                    return None
            except (DivisionByZero, InvalidOperation, OverflowError):
                return None
            return res if res.is_finite() else None
        if isinstance(node, ast.Call):
            fn = node.func.id
            if fn == 'coalesce':
                for arg in node.args:
                    val = eval_node(arg)
                    if val is not None:
                        return val
                return None
            args = [eval_node(arg) for arg in node.args]
            if fn == 'abs':
                return abs(args[0]) if args[0] is not None else None
            if fn == 'round':
                if args[0] is None:
                    return None
                digits = 0 if len(args) == 1 else int(args[1]) if args[1] is not None else 0
                digits = max(0, min(6, digits))
                q = Decimal(1) if digits == 0 else Decimal('1.' + '0' * digits)
                return args[0].quantize(q, rounding=ROUND_HALF_UP)
            present_args = [a for a in args if a is not None]
            if not present_args:
                return None
            return min(present_args) if fn == 'min' else max(present_args)
        return None

    result = eval_node(tree)
    if result is None:
        return None
    return format_decimal(result, precision)


def validate_computed_field_input(body: dict, schema: dict, existing_keys: set[str]) -> dict:
    if not isinstance(body, dict):
        fail('METADATA_FORMULA_INVALID')
    allowed = {'field_key', 'label_ar', 'label_en', 'expression', 'precision', 'unit'}
    if set(body) - allowed or not {'field_key', 'label_ar', 'label_en', 'expression'} <= set(body):
        fail('METADATA_FORMULA_INVALID')
    field_key = str(body['field_key']).strip()
    if not FIELD_KEY_RE.fullmatch(field_key):
        fail('METADATA_KEY_INVALID')
    schema_fields = {f['key']: f for f in schema.get('fields', [])}
    if field_key in schema_fields or field_key in existing_keys:
        fail('METADATA_DUPLICATE_KEY')
    label_ar = str(body['label_ar']).strip()
    label_en = str(body['label_en']).strip()
    if not (1 <= len(label_ar) <= 120) or not (1 <= len(label_en) <= 120):
        fail('METADATA_LABEL_INVALID')
    expression = str(body['expression']).strip()
    _, refs = parse_formula(expression)
    numeric_keys = {k for k, f in schema_fields.items() if f.get('type') in ('integer', 'decimal')}
    if not refs or not refs <= numeric_keys:
        fail('METADATA_FORMULA_FIELD_INVALID')
    precision = body.get('precision', 2)
    if type(precision) is not int or not (0 <= precision <= 6):
        fail('METADATA_FORMULA_INVALID')
    unit = str(body.get('unit', '')).strip()
    if not UNIT_RE.fullmatch(unit):
        fail('METADATA_FORMULA_INVALID')
    return {
        'field_key': field_key,
        'label_ar': label_ar,
        'label_en': label_en,
        'expression': expression,
        'precision': precision,
        'unit': unit,
        'references': sorted(refs),
    }


def validate_computed_field_update(body: dict, schema: dict) -> dict:
    if not isinstance(body, dict) or not body:
        fail('METADATA_FORMULA_INVALID')
    allowed = {'label_ar', 'label_en', 'expression', 'precision', 'unit', 'active'}
    if set(body) - allowed:
        fail('METADATA_FORMULA_INVALID')
    changes = {}
    if 'label_ar' in body:
        label_ar = str(body['label_ar']).strip() if isinstance(body['label_ar'], str) else ''
        if not (1 <= len(label_ar) <= 120):
            fail('METADATA_LABEL_INVALID')
        changes['label_ar'] = label_ar
    if 'label_en' in body:
        label_en = str(body['label_en']).strip() if isinstance(body['label_en'], str) else ''
        if not (1 <= len(label_en) <= 120):
            fail('METADATA_LABEL_INVALID')
        changes['label_en'] = label_en
    if 'expression' in body:
        if not isinstance(body['expression'], str):
            fail('METADATA_FORMULA_INVALID')
        expression = body['expression'].strip()
        _, refs = parse_formula(expression)
        numeric_keys = {f['key'] for f in schema.get('fields', []) if f.get('type') in ('integer', 'decimal')}
        if not refs or not refs <= numeric_keys:
            fail('METADATA_FORMULA_FIELD_INVALID')
        changes['expression'] = expression
    if 'precision' in body:
        precision = body['precision']
        if type(precision) is not int or not (0 <= precision <= 6):
            fail('METADATA_FORMULA_INVALID')
        changes['precision'] = precision
    if 'unit' in body:
        if not isinstance(body['unit'], str):
            fail('METADATA_FORMULA_INVALID')
        unit = body['unit'].strip()
        if not UNIT_RE.fullmatch(unit):
            fail('METADATA_FORMULA_INVALID')
        changes['unit'] = unit
    if 'active' in body:
        if type(body['active']) is not bool:
            fail('METADATA_FORMULA_INVALID')
        changes['active'] = 1 if body['active'] else 0
    return changes


def evaluate_record_computed(computed_defs: list[dict], values: dict, readable_fields: set[str]) -> list[dict]:
    """Evaluate only computed fields whose referenced operands are all readable."""
    results = []
    for item in computed_defs:
        _, refs = parse_formula(item['expression'])
        if not refs <= readable_fields:
            continue
        val = evaluate_formula(item['expression'], values, precision=item.get('precision', 2))
        results.append({
            'id': item['id'],
            'field_key': item['field_key'],
            'label_ar': item['label_ar'],
            'label_en': item['label_en'],
            'unit': item.get('unit', ''),
            'precision': item.get('precision', 2),
            'expression': item['expression'],
            'value': val,
        })
    return results


def compute_aggregates(rows: list[dict], metric_field: str, *, computed_def: dict | None = None,
                       group_by: str | None = None, precision: int = 2) -> dict:
    """Compute exact Decimal count/sum/avg/min/max overall and optionally grouped."""
    def extract_metric(rec: dict) -> Decimal | None:
        vals = rec.get('values') or {}
        if computed_def is not None:
            raw = evaluate_formula(computed_def['expression'], vals, precision=computed_def.get('precision', precision))
            return _to_decimal(raw)
        return _to_decimal(vals.get(metric_field))

    def group_key(rec: dict) -> str:
        if not group_by:
            return '_all'
        if group_by == 'state':
            return str(rec.get('state') or 'unknown')
        raw = (rec.get('values') or {}).get(group_by)
        if raw is None or raw == '':
            return 'غير محدد'
        if isinstance(raw, list):
            return ', '.join(str(x) for x in raw) or 'غير محدد'
        if isinstance(raw, bool):
            return 'نعم' if raw else 'لا'
        return str(raw)

    def summarize(nums: list[Decimal], total_rows: int) -> dict:
        if not nums:
            return {'record_count': total_rows, 'numeric_count': 0, 'sum': None, 'avg': None, 'min': None, 'max': None}
        total = sum(nums, Decimal(0))
        avg = total / Decimal(len(nums))
        return {
            'record_count': total_rows,
            'numeric_count': len(nums),
            'sum': format_decimal(total, precision),
            'avg': format_decimal(avg, precision),
            'min': format_decimal(min(nums), precision),
            'max': format_decimal(max(nums), precision),
        }

    all_nums: list[Decimal] = []
    buckets: dict[str, tuple[list[Decimal], int]] = {}
    for rec in rows:
        val = extract_metric(rec)
        if val is not None:
            all_nums.append(val)
        if group_by:
            gk = group_key(rec)
            nums, cnt = buckets.get(gk, ([], 0))
            if val is not None:
                nums.append(val)
            buckets[gk] = (nums, cnt + 1)

    groups = []
    if group_by:
        for gk, (nums, cnt) in sorted(buckets.items(), key=lambda kv: (-kv[1][1], kv[0])):
            groups.append({'group': gk, **summarize(nums, cnt)})

    return {
        'metric_field': metric_field,
        'group_by': group_by,
        'is_computed': computed_def is not None,
        'unit': (computed_def or {}).get('unit', ''),
        'overall': summarize(all_nums, len(rows)),
        'groups': groups,
    }
