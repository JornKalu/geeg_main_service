import math
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Dict, Any, List
from sqlalchemy.orm import Session
from database.model import (
    get_wallet_by_user_id,
    update_wallet,
    create_transaction,
    get_just_single_user_by_id,
    get_single_profile_by_user_id,
    get_wallet_by_project_id,
    get_just_single_project_by_id,
    get_single_wallet_by_id,
)
from models.wallets import Wallet
from modules.external.korapay import create_virtual_bank_account
from modules.utils.tools import generate_transaction_reference, generate_va_reference

TWO_PLACES = Decimal("0.01")


def _parse_positive_amount(value: Any):
    """Validate and convert an incoming monetary amount to a finite Decimal(15, 2)."""
    try:
        if isinstance(value, bool):
            return None
        if isinstance(value, float) and not math.isfinite(value):
            return None
        dec = Decimal(str(value))
        if not dec.is_finite() or dec <= Decimal("0.00"):
            return None
        return dec.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        return None


def _to_decimal(value: Any) -> Decimal:
    return Decimal(str(value if value is not None else "0.00")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _lock_wallets_by_user_ids(db: Session, user_ids: List[int]) -> Dict[int, Wallet]:
    unique_ids = sorted(set(user_ids))
    if not unique_ids:
        return {}
    wallets = (
        db.query(Wallet)
        .filter(Wallet.user_id.in_(unique_ids), Wallet.deleted_at.is_(None))
        .order_by(Wallet.id.asc())
        .with_for_update()
        .all()
    )
    return {w.user_id: w for w in wallets}


def process_wallet_to_wallet_transfer(db: Session, from_user_id: int, to_user_id: int, amount: float, narration: str = None):
    """
    Handles transferring funds from one user's wallet to another.
    """
    transfer_amount = _parse_positive_amount(amount)
    if transfer_amount is None:
        return {'status': False, 'message': 'Transfer amount must be greater than zero', 'data': None}

    if from_user_id == to_user_id:
        return {'status': False, 'message': 'Cannot transfer funds to your own wallet', 'data': None}

    # 1. Lock both wallets in deterministic ascending Wallet.id order
    wallets_by_user = _lock_wallets_by_user_ids(db, [from_user_id, to_user_id])
    sender_wallet = wallets_by_user.get(from_user_id)
    receiver_wallet = wallets_by_user.get(to_user_id)

    if not sender_wallet:
        return {'status': False, 'message': 'Sender wallet not found', 'data': None}
    if not receiver_wallet:
        return {'status': False, 'message': 'Receiver wallet not found', 'data': None}

    if sender_wallet.status != 1:
        return {'status': False, 'message': 'Sender wallet is inactive or frozen', 'data': None}
    if receiver_wallet.status != 1:
        return {'status': False, 'message': 'Receiver wallet is inactive or frozen', 'data': None}

    # 2. Ensure same currency
    if sender_wallet.currency_id != receiver_wallet.currency_id:
        return {'status': False, 'message': 'Currency mismatch: both wallets must use the same currency', 'data': None}

    # 3. Check sender balance
    from_prev_bal = _to_decimal(sender_wallet.balance)
    if from_prev_bal < transfer_amount:
        return {'status': False, 'message': 'Insufficient wallet balance', 'data': None}

    # 4. Snapshots for audit trail
    from_new_bal = from_prev_bal - transfer_amount
    to_prev_bal = _to_decimal(receiver_wallet.balance)
    to_new_bal = to_prev_bal + transfer_amount

    # 5. Perform updates
    update_wallet(db, id=sender_wallet.id, values={'balance': from_new_bal})
    update_wallet(db, id=receiver_wallet.id, values={'balance': to_new_bal})

    # 6. Generate a unique transaction reference
    reference = generate_transaction_reference(tran_type="wallet_transfer")

    # 7. Create the transaction record
    transaction_data = {
        'from_user_id': from_user_id,
        'to_user_id': to_user_id,
        'from_wallet_id': sender_wallet.id,
        'to_wallet_id': receiver_wallet.id,
        'narration': narration,
        'from_wallet_previous_balance': from_prev_bal,
        'from_wallet_new_balance': from_new_bal,
        'to_wallet_previous_balance': to_prev_bal,
        'to_wallet_new_balance': to_new_bal,
        'status': 1
    }

    transaction = create_transaction(
        db=db,
        transaction_type='wallet_transfer',
        reference=reference,
        amount=transfer_amount,
        total_amount=transfer_amount,
        values=transaction_data,
        commit=False
    )

    return {
        'status': True,
        'message': 'Success',
        'data': transaction
    }


def process_bulk_wallet_to_wallet_transfer(db: Session, from_user_id: int, transfers: List[Dict[str, Any]]):
    """
    Handles transferring funds from one user's wallet to multiple other users' wallets in a bulk operation.
    The entire operation is atomic: if any transfer fails, all transfers are rolled back.
    """
    if not transfers:
        return {'status': False, 'message': 'No transfers provided', 'data': None}

    parsed_transfers = []
    total_amount_to_transfer = Decimal("0.00")
    for i, t in enumerate(transfers):
        to_user_id = t['to_user_id']
        if to_user_id == from_user_id:
            return {'status': False, 'message': 'Cannot transfer funds to your own wallet', 'data': None}
        amt = _parse_positive_amount(t['amount'])
        if amt is None:
            return {'status': False, 'message': f'Transfer amount for recipient {to_user_id} must be greater than zero', 'data': None}
        total_amount_to_transfer += amt
        parsed_transfers.append({
            'to_user_id': to_user_id,
            'amount': amt,
            'narration': t.get('narration'),
            'index': i,
        })

    # Lock sender and all receiver wallets in a single deterministic query ordered by Wallet.id
    all_user_ids = [from_user_id] + [t['to_user_id'] for t in parsed_transfers]
    wallets_by_user = _lock_wallets_by_user_ids(db, all_user_ids)

    sender_wallet = wallets_by_user.get(from_user_id)
    if not sender_wallet:
        return {'status': False, 'message': f'Sender wallet not found for user: {from_user_id}', 'data': None}
    if sender_wallet.status != 1:
        return {'status': False, 'message': 'Sender wallet is inactive or frozen', 'data': None}

    current_sender_balance = _to_decimal(sender_wallet.balance)
    if current_sender_balance < total_amount_to_transfer:
        return {'status': False, 'message': 'Insufficient total balance in sender wallet for all transfers', 'data': None}

    results = []
    receiver_balances: Dict[int, Decimal] = {}
    touched_receiver_wallets: Dict[int, Wallet] = {}

    try:
        for item in parsed_transfers:
            i = item['index']
            to_user_id = item['to_user_id']
            amount = item['amount']
            narration = item['narration']

            receiver_wallet = wallets_by_user.get(to_user_id)
            if not receiver_wallet:
                raise ValueError(f'Receiver wallet not found for user_id: {to_user_id}')
            if receiver_wallet.status != 1:
                raise ValueError(f'Receiver wallet is inactive or frozen for user_id: {to_user_id}')
            if sender_wallet.currency_id != receiver_wallet.currency_id:
                raise ValueError(f'Currency mismatch for transfer to {to_user_id}')
            if current_sender_balance < amount:
                raise ValueError(f'Insufficient balance for transfer to {to_user_id}')

            from_prev_bal = current_sender_balance
            from_new_bal = current_sender_balance - amount
            to_prev_bal = receiver_balances.get(receiver_wallet.id, _to_decimal(receiver_wallet.balance))
            to_new_bal = to_prev_bal + amount

            current_sender_balance = from_new_bal
            receiver_balances[receiver_wallet.id] = to_new_bal
            touched_receiver_wallets[receiver_wallet.id] = receiver_wallet

            reference = generate_transaction_reference(tran_type="bulk_wallet_transfer")
            transaction_data = {
                'from_user_id': from_user_id,
                'to_user_id': to_user_id,
                'from_wallet_id': sender_wallet.id,
                'to_wallet_id': receiver_wallet.id,
                'narration': narration if narration else f"Bulk transfer from {from_user_id} to {to_user_id}",
                'from_wallet_previous_balance': from_prev_bal,
                'from_wallet_new_balance': from_new_bal,
                'to_wallet_previous_balance': to_prev_bal,
                'to_wallet_new_balance': to_new_bal,
                'status': 1
            }

            transaction = create_transaction(
                db=db,
                transaction_type='wallet_transfer',
                reference=reference,
                amount=amount,
                total_amount=amount,
                values=transaction_data,
                commit=False
            )
            results.append({'status': True, 'message': 'Transfer successful', 'data': transaction, 'transfer_index': i})

        # Persist final balance for sender and each unique receiver wallet once
        update_wallet(db, id=sender_wallet.id, values={'balance': current_sender_balance}, commit=False)
        for wallet_id, final_bal in receiver_balances.items():
            update_wallet(db, id=wallet_id, values={'balance': final_bal}, commit=False)

        return {'status': True, 'message': 'All bulk transfers processed successfully', 'data': results}

    except Exception as e:
        db.rollback()
        return {'status': False, 'message': f'Bulk transfer failed: {str(e)}', 'data': []}


def process_bulk_project_wallet_to_wallet_transfer(db: Session, project_id: int, transfers: List[Dict[str, Any]], user_id: int = None):
    """
    Handles transferring funds from a project's wallet to multiple users' wallets in a bulk operation.
    The entire operation is atomic: if any transfer fails, all transfers are rolled back.
    """
    if user_id is not None:
        project = get_just_single_project_by_id(db=db, id=project_id)
        if not project:
            return {'status': False, 'message': 'Project not found', 'data': None}
        if project.created_by != user_id:
            return {'status': False, 'message': 'Unauthorized: only project creator can transfer from project wallet', 'data': None}

    if not transfers:
        return {'status': False, 'message': 'No transfers provided', 'data': None}

    parsed_transfers = []
    total_amount_to_transfer = Decimal("0.00")
    for i, t in enumerate(transfers):
        to_user_id = t['to_user_id']
        amt = _parse_positive_amount(t['amount'])
        if amt is None:
            return {'status': False, 'message': f'Transfer amount for recipient {to_user_id} must be greater than zero', 'data': None}
        total_amount_to_transfer += amt
        parsed_transfers.append({
            'to_user_id': to_user_id,
            'amount': amt,
            'narration': t.get('narration'),
            'index': i,
        })

    unique_receiver_ids = sorted(set(t['to_user_id'] for t in parsed_transfers))
    involved_wallets = (
        db.query(Wallet)
        .filter(
            (Wallet.project_id == project_id) | (Wallet.user_id.in_(unique_receiver_ids)),
            Wallet.deleted_at.is_(None),
        )
        .order_by(Wallet.id.asc())
        .with_for_update()
        .all()
    )

    sender_wallet = None
    receiver_wallets: Dict[int, Wallet] = {}
    for w in involved_wallets:
        if w.project_id == project_id:
            sender_wallet = w
        if w.user_id is not None and w.user_id in unique_receiver_ids:
            receiver_wallets[w.user_id] = w

    if not sender_wallet:
        return {'status': False, 'message': f'Sender wallet not found for project: {project_id}', 'data': None}
    if sender_wallet.status != 1:
        return {'status': False, 'message': 'Project wallet is inactive or frozen', 'data': None}

    current_sender_balance = _to_decimal(sender_wallet.balance)
    if current_sender_balance < total_amount_to_transfer:
        return {'status': False, 'message': 'Insufficient total balance in sender wallet for all transfers', 'data': None}

    results = []
    receiver_balances: Dict[int, Decimal] = {}

    try:
        for item in parsed_transfers:
            i = item['index']
            to_user_id = item['to_user_id']
            amount = item['amount']
            narration = item['narration']

            receiver_wallet = receiver_wallets.get(to_user_id)
            if not receiver_wallet:
                raise ValueError(f'Receiver wallet not found for user_id: {to_user_id}')
            if receiver_wallet.status != 1:
                raise ValueError(f'Receiver wallet is inactive or frozen for user_id: {to_user_id}')
            if sender_wallet.currency_id != receiver_wallet.currency_id:
                raise ValueError(f'Currency mismatch for transfer to {to_user_id}')
            if current_sender_balance < amount:
                raise ValueError(f'Insufficient balance for transfer to {to_user_id}')

            from_prev_bal = current_sender_balance
            from_new_bal = current_sender_balance - amount
            to_prev_bal = receiver_balances.get(receiver_wallet.id, _to_decimal(receiver_wallet.balance))
            to_new_bal = to_prev_bal + amount

            current_sender_balance = from_new_bal
            receiver_balances[receiver_wallet.id] = to_new_bal

            reference = generate_transaction_reference(tran_type="bulk_wallet_transfer")
            transaction_data = {
                'from_user_id': sender_wallet.user_id,
                'to_user_id': to_user_id,
                'from_wallet_id': sender_wallet.id,
                'to_wallet_id': receiver_wallet.id,
                'narration': narration if narration else f"Bulk transfer from {project_id} to {to_user_id}",
                'from_wallet_previous_balance': from_prev_bal,
                'from_wallet_new_balance': from_new_bal,
                'to_wallet_previous_balance': to_prev_bal,
                'to_wallet_new_balance': to_new_bal,
                'status': 1
            }

            transaction = create_transaction(
                db=db,
                transaction_type='wallet_transfer',
                reference=reference,
                amount=amount,
                total_amount=amount,
                values=transaction_data,
                commit=False
            )
            results.append({'status': True, 'message': 'Transfer successful', 'data': transaction, 'transfer_index': i})

        update_wallet(db, id=sender_wallet.id, values={'balance': current_sender_balance}, commit=False)
        for wallet_id, final_bal in receiver_balances.items():
            update_wallet(db, id=wallet_id, values={'balance': final_bal}, commit=False)

        return {'status': True, 'message': 'All bulk transfers processed successfully', 'data': results}

    except Exception as e:
        db.rollback()
        return {'status': False, 'message': f'Bulk transfer failed: {str(e)}', 'data': []}


def generate_virtual_account_number(db: Session, wallet_id: int, user_id: int = None):
    """
    Generates a KoraPay virtual account for a specific wallet,
    dynamically resolving KYC for either Users or Projects.
    """
    # 1. Start with a locked Wallet row to prevent duplicate VA creation
    wallet = get_single_wallet_by_id(db, id=wallet_id, for_update=True)
    if not wallet:
        return {'status': False, 'message': 'Wallet not found', 'data': None}

    if wallet.is_generated == 1:
        return {'status': False, 'message': 'Account already generated', 'data': None}

    # 2. Initialize KoraPay payload variables
    customer_name = ""
    customer_email = ""
    customer_bvn = None
    customer_nin = None
    account_reference = generate_va_reference(wallet_id=wallet_id)

    # 3. Ownership & KYC resolution
    if wallet.user_id:
        if user_id is not None and wallet.user_id != user_id:
            return {'status': False, 'message': 'Unauthorized: you do not own this wallet', 'data': None}

        user = get_just_single_user_by_id(db=db, id=wallet.user_id)
        profile = get_single_profile_by_user_id(db=db, user_id=wallet.user_id)

        if not user or not profile:
            return {'status': False, 'message': 'User or Profile data missing', 'data': None}

        if not profile.bvn:
            return {'status': False, 'message': 'Please add BVN to generate an account', 'data': None}

        customer_name = f"{profile.first_name or ''} {profile.last_name or ''}".strip()
        customer_email = user.email
        customer_bvn = profile.bvn
        if profile.nin:
            customer_nin = profile.nin

    elif wallet.project_id:
        project = get_just_single_project_by_id(db=db, id=wallet.project_id)
        if not project:
            return {'status': False, 'message': 'Project not found', 'data': None}

        if user_id is not None and project.created_by != user_id:
            return {'status': False, 'message': 'Unauthorized: only project creator can generate project virtual account', 'data': None}

        project_owner = get_just_single_user_by_id(db=db, id=project.created_by)
        owner_profile = get_single_profile_by_user_id(db=db, user_id=project.created_by)

        if not project_owner or not owner_profile:
            return {'status': False, 'message': 'Project owner or profile data missing', 'data': None}

        if not owner_profile.bvn:
            return {'status': False, 'message': 'Project owner must add BVN to generate a project account', 'data': None}

        customer_name = f"{owner_profile.first_name or ''} {owner_profile.last_name or ''}".strip()
        customer_email = project_owner.email
        customer_bvn = owner_profile.bvn
        if owner_profile.nin:
            customer_nin = owner_profile.nin

    else:
        return {
            'status': False,
            'message': 'Invalid wallet ownership structure',
            'data': None,
        }

    # 4. Call KoraPay API
    response = create_virtual_bank_account(
        account_reference=account_reference,
        account_name=customer_name,
        customer_full_name=customer_name,
        customer_email=customer_email,
        customer_bvn=customer_bvn,
        customer_nin=customer_nin,
        permanent=True,
    )

    if not response.get('status') or response.get('status_code') != 200:
        return {
            'status': False,
            'message': response.get('message', 'Failed to create virtual account'),
            'data': None,
        }

    resp_data = response.get('data')
    if not isinstance(resp_data, dict) or resp_data.get('status') is False:
        return {
            'status': False,
            'message': resp_data.get('message', 'Failed to create virtual account') if isinstance(resp_data, dict) else 'Invalid response from payment provider',
            'data': None,
        }
    va_data = resp_data.get('data') or {}

    # 5. Update the wallet with the new Virtual Account details
    update_wallet(
        db=db,
        id=wallet.id,
        values={
            'account_name': va_data.get('account_name'),
            'account_number': va_data.get('account_number'),
            'bank_name': va_data.get('bank_name'),
            'bank_code': va_data.get('bank_code'),
            'external_reference': account_reference,
            'is_generated': 1
        }
    )

    return {
        'status': True,
        'message': 'Virtual account generated successfully',
        'data': {
            'account_name': va_data.get('account_name'),
            'account_number': va_data.get('account_number'),
            'bank_name': va_data.get('bank_name')
        }
    }


def _lock_user_and_project_wallets(db: Session, user_id: int, project_id: int):
    wallets = (
        db.query(Wallet)
        .filter(
            (Wallet.user_id == user_id) | (Wallet.project_id == project_id),
            Wallet.deleted_at.is_(None),
        )
        .order_by(Wallet.id.asc())
        .with_for_update()
        .all()
    )
    user_wallet = next((w for w in wallets if w.user_id == user_id), None)
    project_wallet = next((w for w in wallets if w.project_id == project_id), None)
    return user_wallet, project_wallet


def transfer_funds_to_project_wallet(db: Session, user_id: int, project_id: int, amount: float, narration: str = None):
    """
    Transfers funds from a user's personal wallet to a project's wallet.
    """
    project = get_just_single_project_by_id(db=db, id=project_id)
    if project is None:
        return {'status': False, 'message': 'Project not found', 'data': None}

    if project.created_by != user_id:
        return {'status': False, 'message': 'Project can only be funded by creator', 'data': None}

    transfer_amount = _parse_positive_amount(amount)
    if transfer_amount is None:
        return {'status': False, 'message': 'Transfer amount must be greater than zero', 'data': None}

    user_wallet, project_wallet = _lock_user_and_project_wallets(db, user_id=user_id, project_id=project_id)

    if not user_wallet:
        return {'status': False, 'message': 'User wallet not found', 'data': None}
    if not project_wallet:
        return {'status': False, 'message': 'Project wallet not found', 'data': None}
    if user_wallet.status != 1:
        return {'status': False, 'message': 'User wallet is inactive or frozen', 'data': None}
    if project_wallet.status != 1:
        return {'status': False, 'message': 'Project wallet is inactive or frozen', 'data': None}

    if user_wallet.currency_id != project_wallet.currency_id:
        return {'status': False, 'message': 'Currency mismatch: user and project wallets must use the same currency', 'data': None}

    user_prev_bal = _to_decimal(user_wallet.balance)
    if user_prev_bal < transfer_amount:
        return {'status': False, 'message': 'Insufficient balance in user wallet', 'data': None}

    user_new_bal = user_prev_bal - transfer_amount
    project_prev_bal = _to_decimal(project_wallet.balance)
    project_new_bal = project_prev_bal + transfer_amount

    update_wallet(db, id=user_wallet.id, values={'balance': user_new_bal})
    update_wallet(db, id=project_wallet.id, values={'balance': project_new_bal})

    reference = generate_transaction_reference(tran_type="project_deposit")
    transaction_data = {
        'from_user_id': user_id,
        'to_user_id': None,
        'from_wallet_id': user_wallet.id,
        'to_wallet_id': project_wallet.id,
        'narration': narration if narration else f"Transfer to Project {project_id}",
        'from_wallet_previous_balance': user_prev_bal,
        'from_wallet_new_balance': user_new_bal,
        'to_wallet_previous_balance': project_prev_bal,
        'to_wallet_new_balance': project_new_bal,
        'status': 1
    }

    transaction = create_transaction(
        db=db,
        transaction_type='wallet_transfer',
        reference=reference,
        amount=transfer_amount,
        total_amount=transfer_amount,
        values=transaction_data,
        commit=False
    )

    return {
        'status': True,
        'message': 'Funds successfully transferred to project wallet',
        'data': transaction
    }


def transfer_funds_from_project_wallet(db: Session, user_id: int, project_id: int, amount: float, narration: str = None):
    """
    Transfers funds from a project's wallet to a user's personal wallet.
    """
    project = get_just_single_project_by_id(db=db, id=project_id)
    if project is None:
        return {'status': False, 'message': 'Project not found', 'data': None}

    if project.created_by != user_id:
        return {'status': False, 'message': 'Project can only be withdraw by creator', 'data': None}

    transfer_amount = _parse_positive_amount(amount)
    if transfer_amount is None:
        return {'status': False, 'message': 'Transfer amount must be greater than zero', 'data': None}

    user_wallet, project_wallet = _lock_user_and_project_wallets(db, user_id=user_id, project_id=project_id)

    if not project_wallet:
        return {'status': False, 'message': 'Project wallet not found', 'data': None}
    if not user_wallet:
        return {'status': False, 'message': 'User wallet not found', 'data': None}
    if project_wallet.status != 1:
        return {'status': False, 'message': 'Project wallet is inactive or frozen', 'data': None}
    if user_wallet.status != 1:
        return {'status': False, 'message': 'User wallet is inactive or frozen', 'data': None}

    if project_wallet.currency_id != user_wallet.currency_id:
        return {'status': False, 'message': 'Currency mismatch: project and user wallets must use the same currency', 'data': None}

    project_prev_bal = _to_decimal(project_wallet.balance)
    if project_prev_bal < transfer_amount:
        return {'status': False, 'message': 'Insufficient balance in project wallet', 'data': None}

    project_new_bal = project_prev_bal - transfer_amount
    user_prev_bal = _to_decimal(user_wallet.balance)
    user_new_bal = user_prev_bal + transfer_amount

    update_wallet(db, id=project_wallet.id, values={'balance': project_new_bal})
    update_wallet(db, id=user_wallet.id, values={'balance': user_new_bal})

    reference = generate_transaction_reference(tran_type="project_withdrawal")
    transaction_data = {
        'from_user_id': None,
        'to_user_id': user_id,
        'from_wallet_id': project_wallet.id,
        'to_wallet_id': user_wallet.id,
        'narration': narration if narration else f"Withdrawal from Project {project_id}",
        'from_wallet_previous_balance': project_prev_bal,
        'from_wallet_new_balance': project_new_bal,
        'to_wallet_previous_balance': user_prev_bal,
        'to_wallet_new_balance': user_new_bal,
        'status': 1
    }

    transaction = create_transaction(
        db=db,
        transaction_type='wallet_transfer',
        reference=reference,
        amount=transfer_amount,
        total_amount=transfer_amount,
        values=transaction_data,
        commit=False
    )

    return {
        'status': True,
        'message': 'Funds successfully transferred from project wallet to user wallet',
        'data': transaction
    }
