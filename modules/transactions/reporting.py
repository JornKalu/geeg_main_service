import csv
import io
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Any, List
from sqlalchemy import or_
from sqlalchemy.orm import Session

from models.general_settings import get_decimal_setting, get_setting_value
from models.projects import Project
from models.transactions import Transaction, get_transactions
from models.wallets import Wallet

TWO_PLACES = Decimal("0.01")


def compute_tax_breakdown(db: Session, gross_amount: Decimal, tax_type: str = None, tax_rate: float = None) -> Dict[str, Any]:
    """
    Computes tax_type, tax_rate, tax_amount, net_amount respecting general_settings['tax_mode'].
    In 'disabled' mode or when no tax_type is requested, returns zero tax.
    """
    mode = str(get_setting_value(db, "tax_mode", default="reporting")).strip().lower()
    if mode == "disabled" or not tax_type:
        return {
            "tax_type": None,
            "tax_rate": None,
            "tax_amount": Decimal("0.00"),
            "net_amount": gross_amount.quantize(TWO_PLACES, rounding=ROUND_HALF_UP),
        }

    norm_type = tax_type.strip().lower()
    if tax_rate is not None:
        rate = Decimal(str(tax_rate)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    elif norm_type == "wht":
        rate = get_decimal_setting(db, "tax_default_wht_rate", default=Decimal("5.0")).quantize(TWO_PLACES)
    elif norm_type == "vat":
        rate = get_decimal_setting(db, "tax_default_vat_rate", default=Decimal("7.5")).quantize(TWO_PLACES)
    else:
        rate = Decimal("0.00")

    if rate < Decimal("0.00"):
        rate = Decimal("0.00")
    if rate > Decimal("100.00"):
        rate = Decimal("100.00")

    tax_amount = (gross_amount * rate / Decimal("100")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    net_amount = (gross_amount - tax_amount).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    return {
        "tax_type": norm_type,
        "tax_rate": rate,
        "tax_amount": tax_amount,
        "net_amount": net_amount,
    }


def get_owner_project_wallet_ids(db: Session, user_id: int) -> List[int]:
    rows = (
        db.query(Wallet.id)
        .join(Project, Project.id == Wallet.project_id)
        .filter(
            Project.created_by == user_id,
            Project.deleted_at.is_(None),
            Wallet.deleted_at.is_(None),
        )
        .all()
    )
    return [r[0] for r in rows]


def get_user_tags(db: Session, user_id: int) -> List[str]:
    owner_wallet_ids = get_owner_project_wallet_ids(db, user_id)
    tx_filter = [
        Transaction.tag.isnot(None),
        Transaction.deleted_at.is_(None),
    ]
    user_clauses = [Transaction.from_user_id == user_id, Transaction.to_user_id == user_id]
    if owner_wallet_ids:
        user_clauses.extend([
            Transaction.from_wallet_id.in_(owner_wallet_ids),
            Transaction.to_wallet_id.in_(owner_wallet_ids),
        ])
    tx_tags = [
        r[0].strip()
        for r in db.query(Transaction.tag).filter(*tx_filter, or_(*user_clauses)).distinct().all()
        if r[0] and r[0].strip()
    ]
    proj_tags = [
        r[0].strip()
        for r in db.query(Project.tag).filter(Project.created_by == user_id, Project.tag.isnot(None), Project.deleted_at.is_(None)).distinct().all()
        if r[0] and r[0].strip()
    ]
    proj_names = [
        r[0].strip()
        for r in db.query(Project.name).filter(Project.created_by == user_id, Project.deleted_at.is_(None)).distinct().all()
        if r[0] and r[0].strip()
    ]
    seen = set()
    ordered = []
    for item in tx_tags + proj_tags + proj_names:
        key = item.lower()
        if key not in seen:
            seen.add(key)
            ordered.append(item)
    return ordered


def get_transactions_summary(db: Session, user_id: int, filters: Dict) -> Dict[str, Any]:
    owner_wallet_ids = get_owner_project_wallet_ids(db, user_id)
    q_filters = dict(filters)
    q_filters["user_id"] = user_id
    q_filters["owner_project_wallet_ids"] = owner_wallet_ids
    rows = get_transactions(db=db, filters=q_filters).all()

    owner_wallet_set = set(owner_wallet_ids)
    total_in = Decimal("0.00")
    total_out = Decimal("0.00")
    for tx in rows:
        amt = Decimal(str(tx.total_amount if tx.total_amount is not None else (tx.amount or 0)))
        is_in = tx.to_user_id == user_id or (tx.to_wallet_id in owner_wallet_set)
        is_out = tx.from_user_id == user_id or (tx.from_wallet_id in owner_wallet_set)
        if is_in and not is_out:
            total_in += amt
        elif is_out and not is_in:
            total_out += amt

    return {
        "total_in": float(total_in.quantize(TWO_PLACES)),
        "total_out": float(total_out.quantize(TWO_PLACES)),
        "net": float((total_in - total_out).quantize(TWO_PLACES)),
        "count": len(rows),
    }


def export_transactions_csv(db: Session, user_id: int, filters: Dict) -> str:
    owner_wallet_ids = get_owner_project_wallet_ids(db, user_id)
    q_filters = dict(filters)
    q_filters["user_id"] = user_id
    q_filters["owner_project_wallet_ids"] = owner_wallet_ids
    rows = get_transactions(db=db, filters=q_filters).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Reference",
        "Date",
        "Type",
        "Tag",
        "Project ID",
        "Narration",
        "Amount",
        "Fee",
        "Total Amount",
        "Tax Type",
        "Tax Rate (%)",
        "Tax Amount",
        "Net Amount",
        "Status",
        "Recipient/Bank",
    ])
    for tx in rows:
        writer.writerow([
            tx.reference,
            tx.created_at.isoformat() if tx.created_at else "",
            tx.transaction_type,
            tx.tag or "",
            tx.project_id or "",
            tx.narration or "",
            f"{tx.amount:.2f}" if tx.amount is not None else "",
            f"{tx.fee:.2f}" if tx.fee is not None else "0.00",
            f"{tx.total_amount:.2f}" if tx.total_amount is not None else "",
            tx.tax_type or "",
            f"{tx.tax_rate:.2f}" if tx.tax_rate is not None else "",
            f"{tx.tax_amount:.2f}" if tx.tax_amount is not None else "",
            f"{tx.net_amount:.2f}" if tx.net_amount is not None else "",
            tx.status,
            f"{tx.external_account_name or ''} {tx.external_bank_name or ''}".strip(),
        ])
    return buf.getvalue()


def get_tax_summary(db: Session, user_id: int, from_date=None, to_date=None) -> Dict[str, Any]:
    owner_wallet_ids = get_owner_project_wallet_ids(db, user_id)
    q_filters: Dict[str, Any] = {
        "user_id": user_id,
        "owner_project_wallet_ids": owner_wallet_ids,
        "status": 1,
    }
    if from_date is not None:
        q_filters["from_date"] = from_date
    if to_date is not None:
        q_filters["to_date"] = to_date

    rows = get_transactions(db=db, filters=q_filters).all()
    grouped: Dict[str, Dict[str, Decimal]] = {}
    gross_total = Decimal("0.00")
    tax_total = Decimal("0.00")
    net_total = Decimal("0.00")
    taxed_count = 0

    for tx in rows:
        if not tx.tax_type or not tx.tax_amount:
            continue
        amt = Decimal(str(tx.amount or 0))
        t_amt = Decimal(str(tx.tax_amount or 0))
        n_amt = Decimal(str(tx.net_amount if tx.net_amount is not None else (amt - t_amt)))
        key = tx.tax_type.lower()
        bucket = grouped.setdefault(key, {"gross": Decimal("0.00"), "tax": Decimal("0.00"), "net": Decimal("0.00"), "count": Decimal("0")})
        bucket["gross"] += amt
        bucket["tax"] += t_amt
        bucket["net"] += n_amt
        bucket["count"] += Decimal("1")
        gross_total += amt
        tax_total += t_amt
        net_total += n_amt
        taxed_count += 1

    return {
        "tax_mode": get_setting_value(db, "tax_mode", default="reporting"),
        "gross_total": float(gross_total.quantize(TWO_PLACES)),
        "tax_total": float(tax_total.quantize(TWO_PLACES)),
        "net_total": float(net_total.quantize(TWO_PLACES)),
        "count": taxed_count,
        "by_type": {
            k: {
                "gross": float(v["gross"].quantize(TWO_PLACES)),
                "tax": float(v["tax"].quantize(TWO_PLACES)),
                "net": float(v["net"].quantize(TWO_PLACES)),
                "count": int(v["count"]),
            }
            for k, v in grouped.items()
        },
    }
