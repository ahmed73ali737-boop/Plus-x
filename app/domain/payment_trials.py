"""A synthetic checkout and event journal. No billing or entitlement writes."""
import hashlib
import hmac
import json

from app.domain.commercial_plans import MAX_SAFE_INTEGER
from app.domain.errors import Conflict, InvalidInput
from app.domain.tenant_billing import check

SCENARIOS = ('paid', 'failed', 'retry', 'reordered', 'refund', 'mismatch',
             'split_refund', 'excess_refund', 'early_refund', 'double_capture', 'statement_short', 'statement_duplicate', 'refund_retry', 'currency_mismatch',
             'dispute', 'dispute_won')


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def require_match(condition):
    check(condition, 'PAYMENT_TRIAL_CONFLICT', Conflict)


def validate(invoice, command):
    require_match(invoice is not None and invoice['status'] == 'open' and
                  invoice['amount_minor'] == command['amount_minor'] and
                  invoice['currency'] == command['currency'])
    refund = command['refund_minor']
    check(command['scenario'] in SCENARIOS and type(refund) is int and
          type(command['amount_minor']) is int and 0 < command['amount_minor'] <= MAX_SAFE_INTEGER,
          'PAYMENT_TRIAL_INVALID', InvalidInput)
    if command['scenario'] == 'split_refund':
        check(0 < refund < invoice['amount_minor'], 'PAYMENT_TRIAL_SPLIT_INVALID', InvalidInput)
        return
    check((0 < refund <= invoice['amount_minor']) if command['scenario'] == 'refund' else refund == 0,
          'PAYMENT_TRIAL_REFUND_INVALID', InvalidInput)


def project(checkout, events):
    """Reduce already verified events for a single isolated checkout."""
    seen, journal = {}, []
    paid = refunded = sequence = 0
    capture_id = None
    dispute_open = False
    outcome = 'pending'
    for event in events:
        require_match(set(event) == {'checkout_id', 'tenant_id', 'invoice_id', 'currency',
                                     'event_id', 'sequence', 'kind', 'amount_minor'})
        require_match(all(event[k] == checkout[k] for k in ('checkout_id','tenant_id','invoice_id')))
        eid, seq, kind, amount = (event[k] for k in ('event_id','sequence','kind','amount_minor'))
        require_match(isinstance(eid, str) and 0 < len(eid) <= 64 and type(seq) is int and seq > 0
                      and type(amount) is int and 0 < amount <= MAX_SAFE_INTEGER
                      and kind in ('capture','failed','refund','refund_failed','dispute','dispute_won'))
        if eid in seen:
            require_match(seen[eid] == event)
            decision = 'duplicate'
        elif seq <= sequence:
            decision = 'late'
        elif event['currency'] != checkout['currency'] or (kind not in ('refund','dispute','dispute_won') and amount != checkout['amount_minor']):
            decision = 'mismatch'
        elif kind == 'refund_failed':
            decision, sequence = 'refund_failed', seq
        elif kind == 'dispute':
            if not paid or dispute_open or amount > paid - refunded:
                decision = 'unmatched_dispute'
            else:
                decision, sequence, dispute_open, outcome = 'applied', seq, True, 'disputed'
        elif kind == 'dispute_won':
            if not dispute_open:
                decision = 'unmatched_dispute'
            else:
                decision, sequence, dispute_open = 'applied', seq, False
                outcome = 'refunded' if refunded == paid else 'partial_refund' if refunded else 'paid'
        elif kind == 'refund' and amount > paid - refunded:
            decision = 'unmatched_refund'
        elif kind != 'refund' and paid:
            decision = 'already_captured'
        else:
            decision, sequence = 'applied', seq
            if kind == 'capture':
                capture_id = eid
                paid, outcome = amount, 'paid'
            elif kind == 'refund':
                refunded += amount
                outcome = 'refunded' if refunded == paid else 'partial_refund'
            else:
                outcome = 'failed'
        seen[eid] = dict(event)
        journal.append(dict(event_id=eid, sequence=seq, kind=kind, amount_minor=amount,
                            currency=event['currency'], decision=decision, net_after_minor=paid-refunded,
                            reverses_event_id=capture_id if kind == 'refund' and decision == 'applied' else None))
    review = dispute_open or any(row['decision'] in ('mismatch', 'unmatched_refund', 'already_captured', 'unmatched_dispute') for row in journal)
    return dict(events=journal, outcome=outcome, review_required=review, captured_minor=paid,
                refunded_minor=refunded, net_minor=paid-refunded, financial_effect='none',
                provider='local_test_only', simulation_only=True)


def scenario_events(checkout, scenario, refund):
    def event(seq, kind, amount=None):
        return {**checkout, 'event_id': checkout['checkout_id']+'-'+str(seq), 'sequence':seq,
                'kind':kind, 'amount_minor':checkout['amount_minor'] if amount is None else amount}
    captured, failed = event(1,'capture'), event(1,'failed')
    if scenario == 'failed':
        return [failed]
    if scenario == 'refund_retry':
        reversal = event(3, 'refund')
        return [captured, event(2, 'refund_failed'), reversal, reversal]
    if scenario == 'retry':
        return [failed, event(2,'capture'), event(2,'capture')]
    if scenario == 'reordered':
        return [event(2,'capture'), failed, event(2,'capture')]
    if scenario == 'refund':
        reversal = event(2,'refund',refund)
        return [captured, reversal, reversal]
    if scenario == 'split_refund':
        first = event(2, 'refund', refund)
        second = event(3, 'refund', checkout['amount_minor'] - refund)
        return [captured, first, first, second, second]
    if scenario == 'excess_refund':
        excess = event(3, 'refund', 1)
        return [captured, event(2, 'refund'), excess, excess]
    if scenario == 'early_refund':
        # Preserve the unmatched event for review. Redelivery of its ID
        # must not authorize a reversal after capture.
        early = event(2, 'refund')
        return [early, captured, early]
    if scenario == 'double_capture':
        return [captured, event(2, 'capture')]
    if scenario == 'currency_mismatch':
        return [dict(captured, currency='USD' if checkout['currency'] != 'USD' else 'SAR')]
    if scenario == 'mismatch':
        return [event(1,'capture',2 if checkout['amount_minor']==1 else checkout['amount_minor']-1)]
    if scenario == 'dispute':
        disputed = event(2, 'dispute')
        return [captured, disputed, disputed]
    if scenario == 'dispute_won':
        disputed = event(2, 'dispute')
        won = event(3, 'dispute_won')
        return [captured, disputed, won, won]
    return [captured, captured]


class TrialVerifier:
    """In-process test implementation of VerifiedPaymentEvents, never a live provider."""
    capability = {'provider':'local_test_only', 'checkout':False, 'webhooks':False}

    def __init__(self, key):
        self.key = key

    def verify(self, payload, signature):
        expected = hmac.new(self.key, payload, hashlib.sha256).hexdigest()
        check(isinstance(signature, str) and signature.isascii() and hmac.compare_digest(signature, expected),
              'PAYMENT_TRIAL_SIGNATURE_INVALID', InvalidInput)
        return json.loads(payload)


def match_statement(checkout, projected, statement):
    """Reconcile one verified checkout against independently supplied statement rows."""
    required = ('tenant_id', 'checkout_id', 'invoice_id', 'currency')
    expected = {e['event_id']: e['amount_minor'] * (-1 if e['kind']=='refund' else 1)
                for e in projected['events'] if e['decision']=='applied' and e['kind'] in ('capture','refund')}
    matched, used = set(), set()
    mismatch = False
    for row in statement:
        ref, eid = row.get('reference'), row.get('event_id')
        if (not isinstance(ref, str) or not ref.strip() or ref in used or not isinstance(eid, str)
                or eid in matched or eid not in expected or type(row.get('amount_minor')) is not int
                or expected[eid] != row['amount_minor'] or any(row.get(k) != checkout[k] for k in required)):
            mismatch = True
            continue
        matched.add(eid)
        used.add(ref)
    return dict(matched_count=len(matched), missing_count=len(expected)-len(matched),
                confirmed_minor=sum(expected[k] for k in matched),
                complete=bool(expected) and not projected['review_required'] and not mismatch and len(matched)==len(expected),
                mismatch=mismatch, financial_effect='none')


def compare_payout(checkout, snapshot, result, settlement):
    """Never clear an unmatched statement just because two net amounts agree."""
    check(settlement['currency'] == checkout['currency'], 'PAYMENT_TRIAL_INVALID', InvalidInput)
    expected = snapshot['net_minor'] - settlement['fee_minor']
    variance = settlement['payout_minor'] - expected
    check(abs(variance) <= MAX_SAFE_INTEGER, 'PAYMENT_TRIAL_INVALID', InvalidInput)
    return dict(result, complete=result['complete'] and variance == 0,
                mismatch=result['mismatch'] or variance != 0,
                settlement=dict(**settlement, expected_minor=expected, variance_minor=variance))
