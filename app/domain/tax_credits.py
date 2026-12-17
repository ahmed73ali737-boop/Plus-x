"""Per-draft serials. Reversing the last active credit preserves cumulative rounding."""
from app.domain import tax_drafts, trial_journal
from app.domain.tenant_billing import check


def active(history):
    stack = []
    for row in history:
        if row['action'] == 'issue':
            stack.append(row)
        else:
            check(stack and stack[-1]['sequence'] == row['source_sequence'], 'TAX_CREDIT_STALE')
            stack.pop()
    return stack


def summary(draft, history):
    stack = active(history)
    lines = draft.get('lines', [draft])
    remaining = [item['gross_minor'] for item in lines]
    for row in stack:
        remaining[row['line']-1] -= row['gross_minor']
    return dict(sequence=len(history), remaining_by_line=remaining, remaining_gross_minor=sum(remaining),
                remaining_tax_minor=draft['tax_minor']-sum(row['tax_minor'] for row in stack),
                reversible_sequence=stack[-1]['sequence'] if stack else None,
                issued_count=(len(history)+len(stack))//2, financial_effect='none')


def create(draft, history, command):
    check(command['sequence'] == len(history), 'TAX_CREDIT_STALE')
    stack = active(history)
    currency = draft['inputs']['currency']
    sequence = len(history) + 1
    if command['action'] == 'issue':
        check(command['source_sequence'] is None and command['line'] and command['gross_minor']
              and command['reason'] in ('return','price_adjustment'), 'TAX_CREDIT_INVALID')
        check(len(history)+len(stack) < 200, 'TAX_CREDIT_LIMIT')
        parts = [dict(line=r['line'], gross_minor=r['gross_minor']) for r in stack]
        parts.append(dict(line=command['line'], gross_minor=command['gross_minor']))
        part = tax_drafts.credit_schedule(draft, parts)['items'][-1]
        amounts = {k:part[k] for k in ('net_minor','tax_minor','gross_minor')}
        line = part['line']
        prefix = 'SIM-CN'
    else:
        check(command['line'] is None and command['gross_minor'] is None and command['reason']=='correction',
              'TAX_CREDIT_INVALID')
        check(stack and stack[-1]['sequence']==command['source_sequence'], 'TAX_CREDIT_STALE')
        original = stack[-1]
        line = original['line']
        amounts = {k:-original[k] for k in ('net_minor','tax_minor','gross_minor')}
        prefix = 'SIM-VOID'
    return dict(**amounts, sequence=sequence, line=line, source_sequence=command['source_sequence'],
                number=f"{prefix}-{draft['revision']:08d}-{sequence:03d}", currency=currency,
                draft_revision=draft['revision'], draft_number=draft.get('draft_number') or f"SIM-{draft['revision']:08d}",
                reason=command['reason'], action=command['action'], financial_effect='none',
                journal=trial_journal.tax(currency, amounts, -1))


def review(tenant_id, draft, history, through, opening=None):
    """Reproduce a cut without applying today's rates or including later movements."""
    if through is None:
        through = len(history)
    tax_drafts.require_current(0 <= through <= len(history) <= 200)
    simulation = draft.get('credit_schedule') or draft.get('correction')
    tax_drafts.require_current(not simulation or not history)
    items = history[:through]
    currency = draft['inputs']['currency']
    for sequence, item in enumerate(items, 1):
        tax_drafts.require_current(
            item['sequence'] == sequence and item['draft_revision'] == draft['revision']
            and item['currency'] == currency and item['financial_effect'] == 'none'
            and item['net_minor'] + item['tax_minor'] == item['gross_minor'])
    report = dict(schema='plusx.tax-review/1', tenant_id=tenant_id, draft=draft,
                  through_sequence=through, credits=items, financial_effect='none')
    if opening is not None:
        tax_drafts.require_current(not simulation and 0 <= opening <= through)
        report.update(schema='plusx.tax-window/1', window=movement_window(draft, items, opening))
    if not simulation:
        balance = summary(draft, items)
        for key in ('gross_minor', 'tax_minor'):
            remaining = balance['remaining_'+key]
            tax_drafts.require_current(0 <= remaining == draft[key] - sum(row[key] for row in items))
        report['balance'] = dict(balance, remaining_net_minor=balance['remaining_gross_minor']
                                 - balance['remaining_tax_minor'])
    return report


AMOUNTS = ('net_minor', 'tax_minor', 'gross_minor')


def movement_window(draft, items, opening):
    """Signed changes in (opening, through]. Keep cumulative flows exact beyond JS safe integers."""
    require = tax_drafts.require_current
    lines = draft.get('lines', [draft])
    balances = [{key: line[key] for key in AMOUNTS} for line in lines]
    require(all(sum(line[key] for line in balances) == draft[key] for key in AMOUNTS))
    flows = [{kind: dict.fromkeys(AMOUNTS, 0) for kind in ('issued', 'reversed')} for _ in lines]
    stack = []
    start = [row.copy() for row in balances]
    for item in items:
        number = item['line']
        require(type(number) is int and 1 <= number <= len(lines))
        require(all(type(item[key]) is int for key in AMOUNTS))
        if item['action'] == 'issue':
            require(item['source_sequence'] is None and item['gross_minor'] > 0
                    and min(item[key] for key in AMOUNTS) >= 0)
            stack.append(item)
            kind = 'issued'
        else:
            require(item['action'] == 'reverse' and stack and item['source_sequence'] == stack[-1]['sequence'])
            original = stack.pop()
            require(number == original['line'] and all(item[k] == -original[k] for k in AMOUNTS))
            kind = 'reversed'
        index = number - 1
        for key in AMOUNTS:
            balances[index][key] -= item[key]
            require(0 <= balances[index][key] <= lines[index][key])
            if item['sequence'] > opening:
                flows[index][kind][key] += abs(item[key])
        if item['sequence'] == opening:
            start = [row.copy() for row in balances]

    def amounts(values):
        return {key: str(values[key]) for key in AMOUNTS}

    entries = []
    for index, flow in enumerate(flows):
        entries.append(dict(line=index + 1, opening=amounts(start[index]),
                            issued=amounts(flow['issued']), reversed=amounts(flow['reversed']),
                            closing=amounts(balances[index])))
    totals = {kind: {key: str(sum(int(row[kind][key]) for row in entries)) for key in AMOUNTS}
              for kind in ('opening', 'issued', 'reversed', 'closing')}
    return dict(opening_sequence=opening, through_sequence=len(items), movement_count=len(items)-opening,
                totals=totals, lines=entries)
