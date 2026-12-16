"""Conservative, deterministic bank-statement candidate matcher.

This module is a pure proposal engine. It does not confirm deposits, create
accounting entries, or call a bank/DCB provider. Monetary values use Decimal.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from bisect import bisect_left, bisect_right
from itertools import combinations
from typing import Iterable


@dataclass(frozen=True)
class Deposit:
    id: str
    amount: Decimal
    booked_on: date
    bank_reference: str | None = None
    account: str = ""
    currency: str = ""


@dataclass(frozen=True)
class Entry:
    ordinal: int
    amount: Decimal
    booked_on: date
    reference: str | None = None
    direction: str = "CRDT"
    status: str = "BOOK"
    eligible: bool = True
    is_fee: bool = False
    account: str = ""
    currency: str = ""


@dataclass(frozen=True)
class Rules:
    max_group_size: int = 3
    max_delay_days: int = 5
    amount_tolerance: Decimal = Decimal("0.00")
    max_fee: Decimal = Decimal("0.00")
    min_confidence: Decimal = Decimal("0.90")
    ambiguity_margin: Decimal = Decimal("0.08")


@dataclass(frozen=True)
class Candidate:
    deposit_ids: tuple[str, ...]
    entry_ordinals: tuple[int, ...]
    fee_ordinals: tuple[int, ...]
    deposit_total: Decimal
    statement_net: Decimal
    difference: Decimal
    confidence: Decimal
    reasons: tuple[str, ...]
    decision: str

    def as_dict(self) -> dict:
        return {
            "depositIds": list(self.deposit_ids),
            "entryOrdinals": list(self.entry_ordinals),
            "feeOrdinals": list(self.fee_ordinals),
            "depositTotal": str(self.deposit_total),
            "statementNet": str(self.statement_net),
            "difference": str(self.difference),
            "confidence": str(self.confidence),
            "reasons": list(self.reasons),
            "decision": self.decision,
        }


def _groups(items: tuple, max_size: int) -> Iterable[tuple]:
    for size in range(1, min(max_size, len(items)) + 1):
        yield from combinations(items, size)


def propose(deposits: Iterable[Deposit], entries: Iterable[Entry], rules: Rules = Rules()) -> list[Candidate]:
    """Return scored suggestions; never chooses between overlapping candidates.

    A fee is recognized only when the statement adapter explicitly identifies
    a booked debit as a fee. Unknown debits, pending rows, reversals (ineligible
    rows), and cross-account/currency items cannot participate.
    """
    if not 1 <= rules.max_group_size <= 4:
        raise ValueError("max_group_size must be between 1 and 4")
    if rules.max_delay_days < 0 or rules.amount_tolerance < 0 or rules.max_fee < 0:
        raise ValueError("matching limits cannot be negative")
    ds = tuple(d for d in deposits if d.amount > 0)
    credits = tuple(e for e in entries if e.eligible and e.status == "BOOK" and e.direction == "CRDT" and not e.is_fee and e.amount > 0)
    fees = tuple(e for e in entries if e.eligible and e.status == "BOOK" and e.direction == "DBIT" and e.is_fee and e.amount > 0)
    raw: list[Candidate] = []
    credit_index: dict[tuple[str, str, frozenset[str]], dict[Decimal, list[tuple[Entry, ...]]]] = {}
    for cg in _groups(credits, rules.max_group_size):
        account, currency = cg[0].account, cg[0].currency
        if any((e.account, e.currency) != (account, currency) for e in cg):
            continue
        total = sum((e.amount for e in cg), Decimal(0))
        refs = frozenset(e.reference for e in cg if e.reference)
        credit_index.setdefault((account, currency, refs), {}).setdefault(total, []).append(cg)
    sorted_credit: dict[tuple[str, str, frozenset[str]], tuple[list[Decimal], dict[Decimal, list[tuple[Entry, ...]]]]] = {
        key: (sorted(index), index) for key, index in credit_index.items()
    }
    fee_groups = [()] + [g for g in _groups(fees, rules.max_group_size)
                         if sum((e.amount for e in g), Decimal(0)) <= rules.max_fee]

    for dg in _groups(ds, rules.max_group_size):
        daccounts = {(d.account, d.currency) for d in dg}
        if len(daccounts) != 1:
            continue
        dtotal = sum((d.amount for d in dg), Decimal(0))
        drefs = {d.bank_reference for d in dg if d.bank_reference}
        ddate = min(d.booked_on for d in dg)
        account_key = next(iter(daccounts))
        matching_indexes = ([sorted_credit[key] for key in ((account_key[0], account_key[1], frozenset(drefs)),
                                                              (account_key[0], account_key[1], frozenset()))
                            if key in sorted_credit] if drefs else
                            [value for key, value in sorted_credit.items() if key[:2] == account_key])
        if not matching_indexes:
            continue
        for fg in fee_groups:
            fee_total = sum((e.amount for e in fg), Decimal(0))
            target_credit_total = dtotal - fee_total
            for totals, by_total in matching_indexes:
              low = bisect_left(totals, target_credit_total - rules.amount_tolerance)
              high = bisect_right(totals, target_credit_total + rules.amount_tolerance)
              for credit_total in totals[low:high]:
                for cg in by_total[credit_total]:
                    caccounts = {(e.account, e.currency) for e in cg}
                    if len(caccounts) != 1 or next(iter(caccounts)) != account_key:
                        continue
                    crefs = {e.reference for e in cg if e.reference}
                    cdate = min(e.booked_on for e in cg)
                    if abs((cdate - ddate).days) > rules.max_delay_days:
                        continue
                    if fg and any((e.account, e.currency) != account_key for e in fg):
                        continue
                    net = credit_total + fee_total
                    difference = dtotal - net
                    dates = [abs((e.booked_on - d.booked_on).days) for d in dg for e in (*cg, *fg)]
                    if dates and max(dates) > rules.max_delay_days:
                        continue
                    references_complete = bool(drefs) and drefs.issubset(crefs)
                    if drefs and crefs and drefs != crefs:
                        continue
                    amount_score = Decimal("1.00") if difference == 0 else Decimal("0.80")
                    reference_score = Decimal("1.00") if references_complete else (Decimal("0.55") if drefs & crefs else Decimal("0.35"))
                    date_score = Decimal("1.00") if not dates or max(dates) <= 1 else Decimal("0.85")
                    complexity_score = max(Decimal("0.10"), Decimal("1.00") -
                                           Decimal("0.90") * max(0, len(dg) + len(cg) + len(fg) - 2))
                    confidence = (amount_score * Decimal("0.40") + reference_score * Decimal("0.35")
                                  + date_score * Decimal("0.15") + complexity_score * Decimal("0.10"))
                    reasons = ["amount_equal" if difference == 0 else "within_configured_tolerance",
                               "reference_complete" if references_complete else "reference_partial_or_absent",
                               "booking_delay_within_limit"]
                    if fg:
                        reasons.append("explicit_booked_fee_included")
                    raw.append(Candidate(tuple(d.id for d in dg), tuple(e.ordinal for e in cg),
                                         tuple(e.ordinal for e in fg), dtotal, net, difference,
                                         confidence.quantize(Decimal("0.01")), tuple(reasons), "ReviewRequired"))

    raw.sort(key=lambda c: (-c.confidence, c.deposit_ids, c.entry_ordinals, c.fee_ordinals))
    # A proposed auto-match must be the only candidate involving any resource.
    # If a competing candidate exists, preserve both for an independent reviewer.
    uses: dict[tuple[str, str], list[int]] = {}
    for i, c in enumerate(raw):
        for kind, ids in (("d", c.deposit_ids), ("e", c.entry_ordinals), ("f", c.fee_ordinals)):
            for value in ids:
                uses.setdefault((kind, str(value)), []).append(i)
    out = []
    for i, c in enumerate(raw):
        overlaps = any(raw[other].confidence >= c.confidence - rules.ambiguity_margin
                       for kind, ids in (("d", c.deposit_ids), ("e", c.entry_ordinals), ("f", c.fee_ordinals))
                       for value in ids for other in uses[(kind, str(value))]
                       if other != i)
        decision = "Ambiguous" if overlaps else ("AutoCandidate" if c.confidence >= rules.min_confidence else "ReviewRequired")
        out.append(Candidate(c.deposit_ids, c.entry_ordinals, c.fee_ordinals, c.deposit_total,
                             c.statement_net, c.difference, c.confidence, c.reasons, decision))
    return out
