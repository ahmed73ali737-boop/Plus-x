"""Local statement preview from UCAD, no file, CLI or network dependencies."""
from collections import Counter, defaultdict
from decimal import Decimal
import re
from xml.etree import ElementTree


def money(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,26}(\.[0-9]{1,12})?", value):
        raise ValueError("Invalid decimal amount")
    return Decimal(value)


def preview(statement, deposits):
    if re.search(r"<!\s*(DOCTYPE|ENTITY)", statement, re.IGNORECASE):
        raise ValueError("XML declarations for DTDs and entities are unsupported")
    root = ElementTree.fromstring(statement)
    document = re.fullmatch(
        r"\{(urn:iso:std:iso:20022:tech:xsd:camt\.053\.001\.[0-9]{2})\}Document",
        root.tag,
    )
    if not document:
        raise ValueError("Expected an ISO 20022 camt.053 document")
    ns = {"b": document[1]}
    def one(parent, name, optional=False):
        matches = parent.findall("b:" + name, ns)
        if optional and not matches:
            return None
        if len(matches) != 1:
            raise ValueError(f"Expected a single {name}")
        return matches[0]

    def scalar(element):
        if element is None:
            return ""
        if len(element):
            raise ValueError("Expected a scalar statement field")
        return (element.text or "").strip()

    statements = one(root, "BkToCstmrStmt").findall("b:Stmt", ns)
    if not statements:
        raise ValueError("No bank statements found")
    credits = defaultdict(list)
    for stmt in statements:
        iban = scalar(one(one(one(stmt, "Acct"), "Id"), "IBAN"))
        if not iban:
            raise ValueError("Expected a statement account IBAN")
        for entry in stmt.findall("b:Ntry", ns):
            state = one(entry, "Sts")
            if len(state) > 1:
                raise ValueError("Expected a single entry status choice")
            status = scalar(one(state, "Cd")) if len(state) else scalar(state)
            mark = scalar(one(entry, "CdtDbtInd"))
            if status not in ("BOOK", "PDNG", "INFO") or mark not in ("CRDT", "DBIT"):
                raise ValueError("Invalid entry status or credit/debit indicator")
            reference = scalar(one(entry, "AcctSvcrRef", optional=True))
            amount = one(entry, "Amt")
            currency = amount.get("Ccy", "")
            if not re.fullmatch(r"[A-Z]{3}", currency):
                raise ValueError("Expected a credit amount with an ISO currency")
            units = money(scalar(amount))
            reversal = scalar(one(entry, "RvslInd", optional=True))
            if reversal not in ("", "true", "false", "0", "1"):
                raise ValueError("Invalid reversal indicator")
            if reference in ("", "NOTPROVIDED", "NONREF"):
                continue
            eligible = (
                status == "BOOK" and mark == "CRDT"
                and reversal in ("", "false", "0")
                and len(entry.findall("b:NtryDtls", ns)) <= 1
                and len(entry.findall("b:NtryDtls/b:TxDtls", ns)) <= 1
                and not entry.findall("b:NtryDtls/b:Btch", ns)
            )
            reason = "noncredit_or_pending" if status != "BOOK" or mark != "CRDT" else "reversal_or_batch"
            credits[iban, reference].append((eligible, currency, units, reason))
    return match_deposits(credits, deposits)


def preview_mt940(statement, deposits):
    """Read a conservative, unwrapped, single-statement MT940 profile.

    Require opening/closing booked balances and exact balance conservation.
    Only ordinary credits with a distinct bank reference after // can match.
    Other bank variants require explicit profiles, not heuristic parsing.
    """
    from datetime import date
    from decimal import localcontext

    def valid_date(value):
        date(2000 + int(value[:2]), int(value[2:4]), int(value[4:6]))

    def parse_balance(value):
        match = re.fullmatch(r"([CD])([0-9]{6})([A-Z]{3})([0-9]{1,15},[0-9]{0,12})", value)
        if not match:
            raise ValueError("Unsupported MT940 balance")
        sign, day, currency, amount = match.groups()
        valid_date(day)
        number = money(amount.replace(",", ".").rstrip("."))
        return currency, number if sign == "C" else -number

    records = []
    for line in statement.splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r":([0-9]{2}[A-Z]?):([^\r\n]*)", line)
        if not match:
            raise ValueError("Unsupported MT940 envelope or continuation")
        records.append(match.groups())
    tags = [tag for tag, _ in records]
    if tags[:4] != ["20", "25", "28C", "60F"] or tags.count("62F") != 1:
        raise ValueError("Expected a complete MT940 booked statement")
    close_at = tags.index("62F")
    if close_at < 4 or any(tag not in ("64", "65") for tag in tags[close_at + 1:]):
        raise ValueError("Unsupported MT940 closing records")
    account = records[1][1].strip()
    if not account or not records[0][1].strip() or not re.fullmatch(r"[0-9]{1,5}(?:/0*1)?", records[2][1]):
        raise ValueError("Missing MT940 statement identity")
    currency, opening = parse_balance(records[3][1])
    closing_currency, closing = parse_balance(records[close_at][1])
    if records[3][1][1:7] > records[close_at][1][1:7]:
        raise ValueError("MT940 closing date precedes opening date")
    if currency != closing_currency:
        raise ValueError("MT940 balance currencies differ")
    for tag, value in records[close_at + 1:]:
        if parse_balance(value)[0] != currency:
            raise ValueError("MT940 available balance currency differs")
    credits = defaultdict(list)
    previous = None
    with localcontext() as context:
        context.prec = 50
        running = opening
        for tag, value in records[4:close_at]:
            if tag == "86" and previous == "61":
                previous = tag
                continue
            if tag != "61":
                raise ValueError("Unsupported MT940 transaction record")
            previous = tag
            match = re.fullmatch(
                r"([0-9]{6})([0-9]{4})?(RC|RD|C|D)([A-Z])?"
                r"([0-9]{1,15},[0-9]{0,12})([NFS][A-Z0-9]{3})"
                r"([^/]{1,16})(?://([^/]{1,16}))?", value,
            )
            if not match:
                raise ValueError("Unsupported MT940 transaction format")
            day, entry_date, mark, funds, raw_amount, _type, _customer, bank = match.groups()
            valid_date(day)
            if entry_date:
                # Entry date has no year; validate against a leap-capable year.
                date(2000, int(entry_date[:2]), int(entry_date[2:]))
            if funds and funds != currency[-1]:
                raise ValueError("MT940 funds code conflicts with statement currency")
            amount = money(raw_amount.replace(",", ".").rstrip("."))
            running += amount if mark in ("C", "RD") else -amount
            reference = bank.strip() if bank else ""
            if reference in ("", "NONREF", "NOTPROVIDED"):
                continue
            # Keep reversals as ineligible candidates to prevent ambiguous
            # references from becoming an apparently unique positive credit.
            # Ordinary debits cannot match and are kept for the same reason.
            credits[account, reference].append((mark == "C", currency, amount))
        if running != closing:
            raise ValueError("MT940 booked balances do not reconcile")
    return match_deposits(credits, deposits, ineligible_reason="noncredit_or_reversal")


def match_deposits(credits, deposits, ineligible_reason="reversal_or_batch"):
    if not isinstance(deposits, list):
        raise ValueError("Expected a JSON array of deposits")
    required = ("id", "accountReference", "bankReference", "currency", "confirmedAmount")
    for deposit in deposits:
        if not isinstance(deposit, dict):
            raise ValueError("Expected deposit objects")
        if any(not isinstance(deposit.get(field), str) or not deposit[field].strip()
               for field in required):
            raise ValueError("Expected nonempty string deposit fields")
        if not re.fullmatch(r"[A-Z]{3}", deposit["currency"]):
            raise ValueError("Expected an ISO currency")
    ids = set()
    keys = Counter((deposit["accountReference"], deposit["bankReference"]) for deposit in deposits)
    results = []
    for deposit in deposits:
        deposit_id = deposit["id"]
        if not isinstance(deposit_id, str) or not deposit_id or deposit_id in ids:
            raise ValueError("Expected unique nonempty deposit IDs")
        ids.add(deposit_id)
        key = deposit["accountReference"], deposit["bankReference"]
        entries = credits.get(key, [])
        expected = money(deposit["confirmedAmount"])
        status = "unmatched"
        reason = "bank_reference_not_found"
        if len(entries) > 1 or keys[key] > 1:
            status = "ambiguous"
            reason = "duplicate_reference"
        elif entries and expected > 0 and entries[0][:3] == (True, deposit["currency"], expected):
            status = "matched"
            reason = "exact_match"
        elif expected <= 0:
            reason = "nonpositive_confirmed_amount"
        elif entries:
            eligible, currency, amount = entries[0][:3]
            if not eligible:
                reason = entries[0][3] if len(entries[0]) > 3 else ineligible_reason
            elif currency != deposit["currency"]:
                reason = "currency_mismatch"
            elif amount != expected:
                reason = "amount_mismatch"
        results.append({"depositId": deposit_id, "status": status, "reason": reason})
    return {"mode": "preview", "counts": dict(Counter(row["status"] for row in results)),
            "deposits": results}
