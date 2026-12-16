"""Bounded offline alternatives. Suggestions cannot reserve an invoice or bank reference."""
from collections import Counter
import csv
from datetime import date
from decimal import Decimal
import io

from app.domain.bank_candidates import Deposit, Entry, Rules, propose
from app.domain.bank_csv import preview_csv
from app.domain.statement_profile import normalize
from app.domain.commercial_plans import CURRENCIES
from app.domain.errors import InvalidInput
from app.domain.tenant_billing import check


def _credits(content, account):
    content = content.lstrip('\ufeff')
    if len(content.encode('utf-8')) > 262144 or '\x00' in content:
        raise ValueError()
    # Validate the complete running balance, precision, scope and chronology first.
    preview_csv(content, [])
    rows = csv.reader(io.StringIO(content, newline=''), strict=True)
    header = [name.strip() for name in next(rows)]
    parsed = [dict(zip(header, (s.strip() for s in row))) for row in rows if row]
    if len(parsed) > 200 or parsed[0]['account'] != account:
        raise ValueError()
    refs = Counter(r['reference'].upper() for r in parsed)
    entries = []
    for ordinal, row in enumerate(parsed, 1):
        ref = row['reference']
        if (row['status'] != 'BOOK' or Decimal(row['amount']) <= 0 or refs[ref.upper()] > 1
                or ref.upper() in ('NONREF', 'NOTPROVIDED')):
            continue
        entries.append(Entry(ordinal, Decimal(row['amount']), date.fromisoformat(row['date']),
                             reference=ref, account=account, currency=row['currency']))
    if len(entries) > 20:
        raise ValueError()
    return entries, len(parsed)-len(entries)


def suggest(snapshots, command):
    targets = command['items']
    check(set(snapshots) == {r['revision'] for r in targets} and len(snapshots)==len(targets),
          'PAYMENT_TRIAL_CONFLICT')
    check(len({s['inputs']['invoice_id'] for s in snapshots.values()}) == len(targets),
          'PAYMENT_TRIAL_ALTERNATIVES', InvalidInput)
    account = command['account']
    deposits = []
    try:
        credits, excluded = _credits(normalize(command['content'], command.get('profile')), account)
        for target in targets:
            trial = snapshots[target['revision']]
            currency = trial['inputs']['currency']
            digits = CURRENCIES[currency]
            amount = trial['net_minor'] - target['fee_minor']
            if amount <= 0 or digits != trial['minor_unit_exponent']:
                raise ValueError()
            booked = date.fromisoformat(target['booked_on'])
            if booked.isoformat() != target['booked_on']:
                raise ValueError()
            deposits.append(Deposit(str(target['revision']), Decimal(amount).scaleb(-digits),
                                    booked, account=account, currency=currency))
    except (ValueError, KeyError, csv.Error, OverflowError):
        check(False, 'PAYMENT_STATEMENT_INVALID', InvalidInput)
    rules = Rules(max_group_size=command['max_group'], max_delay_days=command['days'])
    options = propose(deposits, credits, rules)
    # A combination of two independent exact pairs adds no useful evidence.
    options = [option for option in options if min(len(option.deposit_ids), len(option.entry_ordinals)) == 1]
    use = Counter(k for o in options for k in (*o.deposit_ids, *o.entry_ordinals))
    by_id = {e.ordinal:e for e in credits}
    items = []
    for option in options[:50]:
        revisions = [int(i) for i in option.deposit_ids]
        entries = [by_id[i] for i in option.entry_ordinals]
        items.append(dict(revisions=revisions, entries=[dict(ordinal=e.ordinal, reference=e.reference) for e in entries],
                          total=str(option.deposit_total), currency=entries[0].currency,
                          ambiguous=any(use[k]>1 for k in (*option.deposit_ids,*option.entry_ordinals)),
                          flagged=any(snapshots[r]['review_required'] for r in revisions)))
    matched = {int(i) for o in options for i in o.deposit_ids}
    return dict(items=items, total=len(options), excluded_rows=excluded, unmatched=sorted(set(snapshots)-matched),
                truncated=len(options)>len(items), review_required=True, simulation_only=True,
                provider_verified=False, financial_effect='none')
