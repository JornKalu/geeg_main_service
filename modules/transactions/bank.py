from typing import Dict, List
from decimal import Decimal
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from database.model import create_bank_account, update_bank_account, delete_bank_account, force_delete_bank_account, get_bank_accounts, get_single_bank_account_by_id, set_default_bank_account, get_just_single_bank_account_by_id, get_wallet_by_user_id, update_wallet, create_transaction, update_transaction, get_single_transaction_by_id
from modules.utils.tools import process_schema_dictionary, generate_transaction_reference
from fastapi_pagination.ext.sqlalchemy import paginate
from modules.external.korapay import payout_bank_transfer
from modules.transactions.reporting import compute_tax_breakdown

def insert_new_bank_account(db: Session, user_id: int, account_name: str, account_number: str, bank_name: str, bank_code: str, is_default: bool = False):
    """
    Inserts a new bank account for a user.
    """
    bank_account = create_bank_account(db=db, user_id=user_id, account_name=account_name, account_number=account_number, bank_name=bank_name, bank_code=bank_code, is_default=is_default, status=1)
    if is_default:
        set_default_bank_account(db=db, user_id=user_id, account_id=bank_account.id)
    return {
        'status': True,
        'message': 'Success',
        'data': bank_account
    }

def update_existing_bank_account(db: Session, id: int, user_id: int, values: Dict = None):
    """
    Updates an existing bank account.
    """
    bank_account = get_just_single_bank_account_by_id(db=db, id=id)
    if bank_account is None:
        return {
            'status': False,
            'message': 'Bank account not found',
        }
    if bank_account.user_id != user_id:
        return {
            'status': False,
            'message': 'You are not authorized to update this bank account',
        }
    values = process_schema_dictionary(info=values or {})
    is_default = values.get('is_default')
    update_bank_account(db=db, id=id, values=values)
    if is_default:
        set_default_bank_account(db=db, user_id=user_id, account_id=id)
    return {
        'status': True,
        'message': 'Success',
    }

def delete_existing_bank_account(db: Session, id: int, user_id: int):
    """
    Deletes an existing bank account.
    """
    bank_account = get_just_single_bank_account_by_id(db=db, id=id)
    if bank_account is None:
        return {
            'status': False,
            'message': 'Bank account not found',
        }
    if bank_account.user_id != user_id:
        return {
            'status': False,
            'message': 'You are not authorized to delete this bank account',
        }
    delete_bank_account(db=db, id=id)
    return {
        'status': True,
        'message': 'Success',
    }

def retrieve_bank_accounts(db: Session, user_id: int, filters: Dict = None):
    """
    Retrieves all bank accounts for a given user.
    """
    query_filters = dict(filters) if filters else {}
    query_filters['user_id'] = user_id
    data = get_bank_accounts(db=db, filters=query_filters)
    return paginate(data)

def retrieve_single_bank_account(db: Session, id: int, user_id: int):
    """
    Retrieves a single bank account by its ID and ensures it belongs to the user.
    """
    bank_account = get_single_bank_account_by_id(db=db, id=id)
    if bank_account is None:
        return {
            'status': False,
            'message': 'Bank account not found',
            'data': None
        }
    if bank_account.user_id != user_id:
        return {
            'status': False,
            'message': 'You are not authorized to view this bank account',
            'data': None
        }
    return {
        'status': True,
        'message': 'Success',
        'data': bank_account
    }

def make_bank_account_default(db: Session, id: int, user_id: int):
    """
    Sets a specific bank account as the default for a user.
    """
    bank_account = get_just_single_bank_account_by_id(db=db, id=id)
    if bank_account is None:
        return {
            'status': False,
            'message': 'Bank account not found',
        }
    if bank_account.user_id != user_id:
        return {
            'status': False,
            'message': 'You are not authorized to set this bank account as default',
        }
    set_default_bank_account(db=db, user_id=user_id, account_id=id)
    return {
        'status': True,
        'message': 'Default bank account set successfully',
    }

def process_external_bank_transfer(
    db: Session, 
    user_id: int, 
    user_email: str,
    bank_account_id: int, 
    amount: float, 
    narration: str = None,
    tag: str = None,
    tax_type: str = None,
    tax_rate: float = None,
):
    """
    Handles transferring funds from a user's wallet to an external bank account.
    Designed for FastAPI generators with auto-commit enabled.
    """
    try:
        transfer_amount = Decimal(str(amount))
    except Exception:
        return {'status': False, 'message': 'Invalid transfer amount', 'data': None}

    if not transfer_amount.is_finite() or transfer_amount <= Decimal('0.00'):
        return {'status': False, 'message': 'Transfer amount must be greater than zero', 'data': None}
    transfer_amount = transfer_amount.quantize(Decimal('0.01'))

    bank_account = get_just_single_bank_account_by_id(db, id=bank_account_id)
    if not bank_account:
        return {'status': False, 'message': 'Bank account not found', 'data': None}
    
    if bank_account.user_id != user_id:
        return {'status': False, 'message': 'You are not authorized to use this bank account', 'data': None}

    if bank_account.status != 1:
        return {'status': False, 'message': 'Selected bank account is inactive', 'data': None}

    # =================================================================
    # PHASE 1: ATOMIC DEBIT & COMMIT (Release DB row lock before network call)
    # =================================================================
    try:
        locked_wallet = get_wallet_by_user_id(db=db, user_id=user_id, for_update=True)

        if not locked_wallet:
            return {'status': False, 'message': 'User wallet not found', 'data': None}

        if locked_wallet.status != 1:
            return {'status': False, 'message': 'User wallet is inactive or frozen', 'data': None}

        current_balance = Decimal(str(locked_wallet.balance)).quantize(Decimal('0.01'))
        if current_balance < transfer_amount:
            return {'status': False, 'message': 'Insufficient wallet balance', 'data': None}

        reference = generate_transaction_reference(tran_type="external_transfer")
        new_balance = current_balance - transfer_amount
        wallet_id = locked_wallet.id

        update_wallet(
            db=db,
            id=wallet_id,
            values={'balance': new_balance},
            commit=False
        )

        tax_info = compute_tax_breakdown(db=db, gross_amount=transfer_amount, tax_type=tax_type, tax_rate=tax_rate)

        transaction_data = {
            'from_user_id': user_id,
            'from_wallet_id': wallet_id,
            'bank_account_id': bank_account_id,
            'tag': tag,
            'tax_type': tax_info['tax_type'],
            'tax_rate': tax_info['tax_rate'],
            'tax_amount': tax_info['tax_amount'],
            'net_amount': tax_info['net_amount'],
            'provider': 'korapay',
            'narration': narration if narration else f"Withdrawal to {bank_account.bank_name} ({bank_account.account_number})",
            'from_wallet_previous_balance': current_balance,
            'from_wallet_new_balance': new_balance,
            'status': 0,
            'external_account_name': bank_account.account_name,
            'external_account_number': bank_account.account_number,
            'external_bank_name': bank_account.bank_name
        }

        transaction = create_transaction(
            db=db,
            transaction_type='external_transfer',
            reference=reference,
            amount=transfer_amount,
            total_amount=transfer_amount,
            values=transaction_data,
            commit=True
        )
        transaction_id = transaction.id

    except SQLAlchemyError:
        db.rollback()
        return {'status': False, 'message': 'Database error staging transaction.', 'data': None}

    # =================================================================
    # PHASE 2: THE NETWORK CALL (No DB row lock held)
    # =================================================================
    try:
        payout_response = payout_bank_transfer(
            amount=float(transfer_amount),
            reference=reference,
            bank_code=bank_account.bank_code,
            account_number=bank_account.account_number,
            customer_email=user_email,
            customer_name=bank_account.account_name,
            narration=narration or "Geeg Withdraw"
        )
    except Exception:
        return {
            'status': True,
            'message': 'Transfer initiated; awaiting gateway verification.',
            'data': transaction
        }

    # =================================================================
    # PHASE 3: RECONCILIATION
    # =================================================================
    # Network timeout or transport error: do NOT refund (gateway may have executed payout)
    if payout_response.get('network_error') or not payout_response.get('status'):
        return {
            'status': True,
            'message': 'Transfer initiated; awaiting gateway verification.',
            'data': transaction
        }

    status_code = payout_response.get('status_code', 0)
    kora_body = payout_response.get('data')
    is_definitive_rejection = (
        status_code in (400, 401, 403, 422)
        or (isinstance(kora_body, dict) and kora_body.get('status') is False)
    )

    if is_definitive_rejection:
        # Lock transaction and wallet to safely refund (idempotent against concurrent webhooks)
        locked_tx = get_single_transaction_by_id(db=db, id=transaction_id, for_update=True)
        if locked_tx and locked_tx.status == 0:
            locked_wallet = get_wallet_by_user_id(db=db, user_id=user_id, for_update=True)
            if locked_wallet:
                refund_balance = Decimal(str(locked_wallet.balance)).quantize(Decimal('0.01')) + transfer_amount
                update_wallet(db, id=locked_wallet.id, values={'balance': refund_balance}, commit=False)
            update_transaction(
                db,
                id=transaction_id,
                values={'status': 2, 'meta_data': payout_response},
                commit=True
            )
        msg = (
            kora_body.get('message', 'Transfer rejected by payment provider')
            if isinstance(kora_body, dict)
            else 'Transfer rejected by payment provider'
        )
        return {
            'status': False,
            'message': msg,
            'data': kora_body
        }

    if status_code >= 500:
        # Ambiguous gateway 5xx: leave pending for webhook/reconciliation
        return {
            'status': True,
            'message': 'Transfer initiated; awaiting gateway verification.',
            'data': transaction
        }

    # KoraPay accepted the payout into their queue
    kora_nested = kora_body.get('data') if isinstance(kora_body, dict) and isinstance(kora_body.get('data'), dict) else {}
    update_transaction(
        db,
        id=transaction_id,
        values={
            'external_reference': kora_nested.get('reference'),
            'meta_data': payout_response
        },
        commit=True
    )

    db.refresh(transaction)
    return {
        'status': True,
        'message': 'Success',
        'data': transaction
    }