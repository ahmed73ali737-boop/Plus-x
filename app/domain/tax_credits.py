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
