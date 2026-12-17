"""Immutable balanced double-entry ledger for the staging simulation only.

Postings are integer paisa. Every journal must have total debits == total
credits. Journals are append-only; refunds/settlements post compensating or
follow-up journals instead of modifying or deleting prior entries.
"""
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.ledger import (
    LedgerAccount, LedgerAccountType, LedgerDirection, LedgerJournal, LedgerPosting,
)

ACCOUNT_PROVIDER_CLEARING = "PROVIDER_CLEARING"
ACCOUNT_MERCHANT_PAYABLE = "MERCHANT_PAYABLE"
ACCOUNT_COMMISSION_REVENUE = "COMMISSION_REVENUE"

_CHART = [
    (ACCOUNT_PROVIDER_CLEARING, "Simulated provider clearing", LedgerAccountType.ASSET),
    (ACCOUNT_MERCHANT_PAYABLE, "Simulated merchant payable", LedgerAccountType.LIABILITY),
    (ACCOUNT_COMMISSION_REVENUE, "Simulated commission revenue", LedgerAccountType.REVENUE),
]


def ensure_chart_of_accounts(db: Session) -> dict[str, LedgerAccount]:
    accounts: dict[str, LedgerAccount] = {}
    for code, name, account_type in _CHART:
        account = db.query(LedgerAccount).filter(LedgerAccount.code == code).first()
        if account is None:
            account = LedgerAccount(
                code=code,
                name=name,
                account_type=account_type,
                currency=settings.DEFAULT_CURRENCY,
                is_simulated=True,
            )
            db.add(account)
            db.flush()
        accounts[code] = account
    return accounts


def get_account(db: Session, code: str) -> LedgerAccount:
    account = db.query(LedgerAccount).filter(LedgerAccount.code == code).first()
    if account is None:
        accounts = ensure_chart_of_accounts(db)
        account = accounts.get(code)
    if account is None:
        raise ValueError(f"Unknown ledger account: {code}")
    return account


def post_journal(
    db: Session,
    journal_key: str,
    source_type: str,
    source_id: str,
    description: str,
    postings: list[tuple[str, LedgerDirection, int]],
    currency: str = "NPR",
) -> LedgerJournal:
    """Create an immutable balanced journal, idempotently by journal_key."""
    if not journal_key or len(journal_key) > 160:
        raise ValueError("journal_key is required and must be <= 160 chars")
    existing = db.query(LedgerJournal).filter(LedgerJournal.journal_key == journal_key).first()
    if existing is not None:
        return existing

    cleaned: list[tuple[str, LedgerDirection, int]] = []
    total_debit = 0
    total_credit = 0
    for code, direction, amount in postings:
        if not isinstance(amount, int) or isinstance(amount, bool):
            raise ValueError("Ledger amounts must be integer minor units")
        if amount < 0:
            raise ValueError("Ledger posting amount cannot be negative")
        if amount == 0:
            continue
        if direction not in (LedgerDirection.DEBIT, LedgerDirection.CREDIT):
            raise ValueError("Invalid ledger direction")
        cleaned.append((code, direction, amount))
        if direction == LedgerDirection.DEBIT:
            total_debit += amount
        else:
            total_credit += amount

    if not cleaned:
        raise ValueError("Journal must contain at least one non-zero posting")
    if total_debit != total_credit:
        raise ValueError(
            f"Unbalanced journal rejected: debits={total_debit} credits={total_credit}"
        )

    accounts = ensure_chart_of_accounts(db)
    journal = LedgerJournal(
        journal_key=journal_key,
        source_type=source_type,
        source_id=source_id,
        description=description,
        is_simulated=True,
        simulation_label=settings.SIMULATION_LABEL,
    )
    db.add(journal)
    db.flush()

    for code, direction, amount in cleaned:
        if code not in accounts:
            raise ValueError(f"Unknown ledger account: {code}")
        db.add(LedgerPosting(
            journal_id=journal.id,
            account_id=accounts[code].id,
            direction=direction,
            amount_cents=amount,
            currency=currency,
        ))
    db.flush()
    return journal


def journal_total_debit_credit(db: Session, journal_id: str) -> tuple[int, int]:
    rows = (
        db.query(LedgerPosting.direction, func.sum(LedgerPosting.amount_cents))
        .filter(LedgerPosting.journal_id == journal_id)
        .group_by(LedgerPosting.direction)
        .all()
    )
    debit = sum(amount for direction, amount in rows if direction == LedgerDirection.DEBIT)
    credit = sum(amount for direction, amount in rows if direction == LedgerDirection.CREDIT)
    return int(debit or 0), int(credit or 0)


def account_net_debit_cents(db: Session, code: str) -> int:
    account = get_account(db, code)
    rows = db.query(LedgerPosting).filter(LedgerPosting.account_id == account.id).all()
    total = 0
    for posting in rows:
        if posting.direction == LedgerDirection.DEBIT:
            total += posting.amount_cents
        else:
            total -= posting.amount_cents
    return total


def verify_all_journals_balanced(db: Session) -> list[dict]:
    issues: list[dict] = []
    journals = db.query(LedgerJournal).all()
    for journal in journals:
        debit, credit = journal_total_debit_credit(db, journal.id)
        if debit != credit or debit == 0:
            issues.append({
                "journal_id": journal.id,
                "journal_key": journal.journal_key,
                "debit_cents": debit,
                "credit_cents": credit,
            })
    return issues
