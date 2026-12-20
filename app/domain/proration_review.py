"""One stored scenario and its exact compensation. No ledger posting."""
from collections import Counter
import csv
import hashlib
import io
import json
import re

from app.domain import proration, trial_journal
from app.domain.errors import DomainError, InvalidInput
from app.domain.tenant_billing import check
from app.domain.tenant_decisions import allocation, validate


ACCOUNTS = ('receivable', 'subscription', 'cash', 'applied_credit')
DESTINATIONS = ('carry', 'offset', 'refund_review')
FIELDS = ('trial_digest','revision','entry','line','kind','currency','account','debit_minor','credit_minor')
INVALID = 'PRORATION_EVIDENCE_INCOMPLETE'


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'))


def _same(actual, expected):
    check(_encode(actual) == _encode(expected), INVALID)


def _movements(original, reversal):
    quote = original['preview']
    sim = quote['simulation']
    _same(sim, proration.calculate(sim['policy'], sim['old_price'], sim['new_price'],
                                   sim['period_start'], sim['period_end'], sim['effective_at']))
    delta = sim['difference_minor']
    first = proration.settlement(delta, original['inputs'].get('settlements', []))
    policy = original.get('policy')
    distribution = None
    if policy is not None:
        validate('proration', policy['values'])
        check(delta < 0 and policy['values']['currency'] == sim['currency'], INVALID)
        distribution = allocation(first['remaining_minor'], policy['values'])
    sequence = [(original, first, 'simulate', delta)]
    if reversal is not None:
        check(reversal['revision'] > original['revision'] and
              reversal['inputs']['original_revision'] == original['revision'] and
              not reversal['inputs'].get('settlements'), INVALID)
        sequence.append((reversal, proration.compensate(first), 'reverse', -delta))
    for item, ledger, action, value in sequence:
        check(item['inputs']['action'] == action and item['financial_effect'] == 'none'
              and item['inputs']['preview_key'] == quote['request_key'], INVALID)
        _same(item['preview'], quote)
        _same(item['delta_minor'], value)
        _same(item['ledger'], ledger)
        _same(item['resulting_minor'], ledger['remaining_minor'])
        _same(item.get('policy'), policy)
        if action == 'reverse' and distribution is not None:
            distribution = {k:-v for k,v in distribution.items()}
        _same(item.get('allocation'), distribution)
        _same(item['journals'], trial_journal.proration(item))
    return sequence


def _entries(item, ledger, action, include_allocation):
    # The optional projection reclassifies credit, never posts a refund or applies an offset.
    rows = [(movement['kind'], item['journals'][i] if movement['movement_minor'] else None)
            for i, movement in enumerate(ledger['entries'])]
    if include_allocation:
        portions = item['allocation']
        amounts = [(name, -portions[name+'_minor']) for name in DESTINATIONS]
        journal = trial_journal.entry(item['preview']['simulation']['currency'],
                                      ('receivable', -sum(n for _, n in amounts)), *amounts)
        if action == 'reverse':
            rows.insert(0, ('reverse_allocation', journal))
        else:
            rows.append(('allocation', journal))
    return rows


def worksheet(tenant_id, original, reversal, mapping, *, include_allocation=False):
    accounts = ACCOUNTS + DESTINATIONS if include_allocation else ACCOUNTS
    codes = {key:mapping.get(key, key) for key in accounts}
    check(not set(mapping)-set(accounts) and all(
        isinstance(v,str) and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,31}',v) for v in codes.values())
        and len({v.upper() for v in codes.values()})==len(codes), 'PRORATION_ACCOUNTS_INVALID', InvalidInput)
    try:
        sequence = _movements(original, reversal)
    except (DomainError, KeyError, ValueError, TypeError, AttributeError, OverflowError):
        check(False, INVALID)
    currency = original['preview']['simulation']['currency']
    if include_allocation:
        check(original.get('allocation') and original['resulting_minor'] < 0,
              'PRORATION_ALLOCATION_UNAVAILABLE')
    version = 'plusx.trial.allocation.v1' if include_allocation else 'plusx.trial.v1'
    digest = hashlib.sha256(_encode([version,tenant_id,original,reversal,codes]).encode()).hexdigest()
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow(FIELDS)
    totals = {code:[0,0] for code in codes.values()}
    count = 0
    for item, ledger, action, _ in sequence:
        entries = _entries(item, ledger, action, include_allocation)
        for index, (kind, journal) in enumerate(entries, 1):
            key = ['trial-'+digest,item['revision'],index]
            if journal is None:
                # Preserve provenance for a zero difference without inventing ledger lines.
                writer.writerow(key+[0,'zero',currency,'none',0,0])
                count += 1
                continue
            for number, line in enumerate(journal['lines'],1):
                code = codes[line['account']]
                debit, credit = line['debit_minor'], line['credit_minor']
                totals[code][0] += debit
                totals[code][1] += credit
                writer.writerow(key+[number,kind,currency,code,debit,credit])
                count += 1
    balances = [dict(account=code,debit_minor=str(d),credit_minor=str(c),net_minor=str(d-c))
                for code,(d,c) in totals.items() if d or c]
    check(not reversal or all(r['net_minor']=='0' for r in balances), INVALID)
    if include_allocation:
        debit, credit = totals[codes['receivable']]
        check(debit == credit, INVALID)
    return dict(include_allocation=include_allocation, csv=output.getvalue(),digest=digest,balances=balances,rows=count,
                original_revision=original['revision'],reversal_revision=reversal['revision'] if reversal else None,
                currency=currency,remaining_minor=sequence[-1][1]['remaining_minor'],financial_effect='none')


def compare(sheet, content):
    """No imported values are rendered or retained. Reordering is permitted."""
    def parse(text):
        reader = csv.reader(io.StringIO(text.removeprefix('\ufeff'),newline=''),strict=True)
        check(tuple(next(reader,[]))==FIELDS,'PRORATION_CSV_INVALID',InvalidInput)
        rows={}
        for n,row in enumerate(reader,1):
            check(n<=200 and len(row)==len(FIELDS) and all(len(v)<=80 for v in row),
                  'PRORATION_CSV_INVALID',InvalidInput)
            key=tuple(row[1:4])
            rows.setdefault(key,[]).append(row)
        return rows
    try:
        expected, supplied = parse(sheet['csv']), parse(content)
    except (csv.Error,UnicodeError):
        raise InvalidInput('PRORATION_CSV_INVALID') from None
    supplied_debit=0
    supplied_credit=0
    entry_totals={}
    parse_ok=True
    for rows in supplied.values():
        for row in rows:
            try:
                d=int(row[7])
                c=int(row[8])
                if d<0 or c<0:
                    parse_ok=False
                    continue
            except ValueError:
                parse_ok=False
                continue
            supplied_debit+=d
            supplied_credit+=c
            ek=(row[1],row[2])
            et=entry_totals.setdefault(ek,[0,0])
            et[0]+=d
            et[1]+=c
    unbalanced_entries=[dict(revision=int(k[0]),entry=int(k[1]),debit_minor=str(v[0]),credit_minor=str(v[1]))
                        for k,v in sorted(entry_totals.items()) if v[0]!=v[1] and k[0].isdigit() and k[1].isdigit()]
    counts=Counter()
    issues=[]
    for key, (row,) in expected.items():
        group=supplied.pop(key,[])
        if not group:
            fields=['missing']
        elif len(group)>1:
            fields=['duplicate']
        else:
            fields=[name for name,a,b in zip(FIELDS,row,group[0]) if a!=b]
        if fields:
            counts.update(fields)
            issues.append(dict(revision=int(key[0]),entry=int(key[1]),line=int(key[2]),fields=fields))
    extras=sum(map(len,supplied.values()))
    return dict(matched=not issues and not extras,extra_rows=extras,errors=dict(counts),
                issues=issues,matched_rows=len(expected)-len(issues),
                supplied_debit_minor=str(supplied_debit),supplied_credit_minor=str(supplied_credit),
                supplied_balanced=parse_ok and supplied_debit==supplied_credit and not unbalanced_entries,
                unbalanced_entries=unbalanced_entries)
