"""A synthetic checkout and event journal. No billing or entitlement writes."""
import hashlib
import hmac
import json

from app.domain.commercial_plans import MAX_SAFE_INTEGER
from app.domain.errors import Conflict, InvalidInput
from app.domain.tenant_billing import check

SCENARIOS = ('paid', 'failed', 'retry', 'reordered', 'refund', 'mismatch')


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
    check((0 < refund <= invoice['amount_minor']) if command['scenario'] == 'refund' else refund == 0,
          'PAYMENT_TRIAL_REFUND_INVALID', InvalidInput)


def project(checkout, events):
    """Reduce already verified events for a single isolated checkout."""
    seen, journal = {}, []
    paid = refunded = sequence = 0
    outcome = 'pending'
    for event in events:
        require_match(set(event) == {'checkout_id', 'tenant_id', 'invoice_id', 'currency',
                                     'event_id', 'sequence', 'kind', 'amount_minor'})
        require_match(all(event[k] == checkout[k] for k in ('checkout_id','tenant_id','invoice_id')))
        eid, seq, kind, amount = (event[k] for k in ('event_id','sequence','kind','amount_minor'))
        require_match(isinstance(eid, str) and 0 < len(eid) <= 64 and type(seq) is int and seq > 0
                      and type(amount) is int and 0 < amount <= MAX_SAFE_INTEGER
                      and kind in ('capture','failed','refund'))
        if eid in seen:
            require_match(seen[eid] == event)
            decision = 'duplicate'
        elif seq <= sequence:
            decision = 'late'
        elif event['currency'] != checkout['currency'] or (kind != 'refund' and amount != checkout['amount_minor']):
            decision = 'mismatch'
        elif kind == 'refund' and amount > paid - refunded:
            decision = 'unmatched_refund'
        elif kind != 'refund' and paid:
            decision = 'already_captured'
        else:
            decision, sequence = 'applied', seq
            if kind == 'capture':
                paid, outcome = amount, 'paid'
            elif kind == 'refund':
                refunded += amount
                outcome = 'refunded' if refunded == paid else 'partial_refund'
            else:
                outcome = 'failed'
        seen[eid] = dict(event)
        journal.append(dict(event_id=eid, sequence=seq, kind=kind, amount_minor=amount,
                            currency=event['currency'], decision=decision))
    review = any(row['decision'] in ('mismatch','unmatched_refund') for row in journal)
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
    if scenario == 'retry':
        return [failed, event(2,'capture'), event(2,'capture')]
    if scenario == 'reordered':
        return [event(2,'capture'), failed, event(2,'capture')]
    if scenario == 'refund':
        reversal = event(2,'refund',refund)
        return [captured, reversal, reversal]
    if scenario == 'mismatch':
        return [event(1,'capture',2 if checkout['amount_minor']==1 else checkout['amount_minor']-1)]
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
