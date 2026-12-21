from typing import Dict, Any
import hmac
import hashlib
import logging
from decimal import Decimal
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from settings.config import load_env_config
from database.model import (
    Transaction, 
    create_transaction, 
    get_transaction_by_reference,
    get_transaction_by_external_reference, 
    update_wallet, 
    get_single_wallet_by_id, 
    update_transaction, 
    get_just_single_user_by_id
)
from models.wallets import get_wallet_by_external_reference
from modules.utils.tools import generate_transaction_reference
from modules.messaging.email import e_notification

logger = logging.getLogger(__name__)
config = load_env_config()

def verify_korapay_signature(body: bytes, headers: Dict) -> bool:
    """
    Verifies the authenticity of the KoraPay webhook request using HMAC SHA256.
    """
    korapay_signature = headers.get("x-korapay-signature")
    if not korapay_signature:
        print("KoraPay signature header missing.")
        return False

    secret_key = config['korapay_secret_key'].encode('utf-8')
    computed_signature = hmac.new(secret_key, body, hashlib.sha256).hexdigest()

    if not hmac.compare_digest(korapay_signature, computed_signature):
        print("Signature mismatch. Webhook rejected.")
        return False
    
    return True


def process_korapay_event(db: Session, payload: Dict) -> Dict:
    """
    The KoraPay 'Mailroom'. Dispatches events to their specific handlers based on the official docs.
    """
    event_type = payload.get("event")
    data = payload.get("data")

    if not event_type or not data:
        return {"status": "error", "message": "Invalid KoraPay event structure"}

    print(f"Processing KoraPay event: {event_type}")

    # SCENARIO 1: INBOUND DEPOSITS (Virtual Accounts, Cards, etc.)
    if event_type == "charge.success":
        # Check if this charge specifically contains Virtual Account details
        if "virtual_bank_account_details" in data:
            return handle_virtual_account_payment(db, data)
        else:
            print("Received a standard card/web charge webhook. Implement specific handler if needed.")
            return {"status": "success", "message": "Standard charge received."}
             
    # SCENARIO 2: OUTBOUND TRANSFERS (Withdrawals)
    elif event_type in ["transfer.success", "transfer.failed"]:
        return handle_outbound_transfer_webhook(db, event_type, data)

    else:
        print(f"Unhandled KoraPay event type: {event_type}")
        return {"status": "success", "message": "Event received but not processed."}


def handle_virtual_account_payment(db: Session, payment_data: Dict) -> Dict:
    """
    Processes an INBOUND deposit to a Virtual Account from a 'charge.success' event.
    """
    try:
        amount = Decimal(str(payment_data.get("amount", 0))).quantize(Decimal("0.01"))
        if not amount.is_finite() or amount <= Decimal("0.00"):
            return {"status": "error", "message": "Invalid deposit amount"}

        currency = payment_data.get("currency")
        korapay_reference = payment_data.get("reference")
        if not korapay_reference:
            return {"status": "error", "message": "Missing transaction reference"}

        narration = payment_data.get("description", "Virtual account deposit")
        customer_info = payment_data.get("customer", {}) or {}
        virtual_bank_account_details = payment_data.get("virtual_bank_account_details", {}) or {}

        # 1. Extract Sender & VA Details
        account_name = None
        account_number = None
        bank_name = None
        account_reference = ""

        payer = virtual_bank_account_details.get("payer_bank_account", {}) or {}
        if payer:
            account_name = payer.get('account_name')
            account_number = payer.get('account_number')
            bank_name = payer.get('bank_name')

        va = virtual_bank_account_details.get("virtual_bank_account", {}) or {}
        if va:
            account_reference = va.get("account_reference", "")

        if not account_reference:
            return {"status": "error", "message": "Missing virtual account reference"}

        # 2. Look up wallet directly by persisted external_reference with row lock
        locked_wallet = get_wallet_by_external_reference(db=db, external_reference=account_reference, for_update=True)
        if not locked_wallet:
            # Fallback for legacy references shaped like VA_WLT_<id>_<rand> or VA_WLT_<id>
            parts = account_reference.split('_')
            if len(parts) >= 3 and parts[0] == "VA" and parts[2].isdigit():
                locked_wallet = get_single_wallet_by_id(db=db, id=int(parts[2]), for_update=True)

        if not locked_wallet:
            return {"status": "error", "message": "Target wallet not found"}

        # 3. Idempotency check AFTER acquiring wallet lock
        existing_transaction = db.query(Transaction).filter_by(
            external_reference=korapay_reference,
            deleted_at=None
        ).first()

        if existing_transaction:
            return {"status": "success", "message": "Duplicate event, already processed."}

        # 4. Atomic Ledger Update
        prev_balance = Decimal(str(locked_wallet.balance)).quantize(Decimal("0.01"))
        new_balance = prev_balance + amount

        update_wallet(db, id=locked_wallet.id, values={'balance': new_balance}, commit=False)

        internal_reference = generate_transaction_reference(tran_type="deposit")
        transaction_data = {
            'to_user_id': locked_wallet.user_id,
            'to_wallet_id': locked_wallet.id,
            'narration': narration,
            'to_wallet_previous_balance': prev_balance,
            'to_wallet_new_balance': new_balance,
            'status': 1,  # 1 = completed
            'provider': 'korapay',
            'external_reference': korapay_reference,
            'external_account_name': account_name,
            'external_account_number': account_number,
            'external_bank_name': bank_name,
            'meta_data': payment_data
        }

        try:
            create_transaction(
                db=db,
                transaction_type='deposit',
                reference=internal_reference,
                amount=amount,
                total_amount=amount,
                values=transaction_data,
                commit=True
            )
        except IntegrityError:
            db.rollback()
            return {"status": "success", "message": "Duplicate event, already processed."}

        # 5. Notify User (best-effort after commit)
        user_email = customer_info.get("email")
        if user_email:
            try:
                e_notification(
                    email=user_email,
                    title="Deposit Successful",
                    sub_title=f"Your account was credited with {currency} {amount:,.2f}",
                    recipient_name=customer_info.get("name", "Valued Customer"),
                    msg=f"A deposit of {currency} {amount:,.2f} has been successfully credited. New balance: {currency} {new_balance:,.2f}."
                )
            except Exception:
                logger.exception("Failed to send deposit notification email")

        return {"status": "success", "message": "Virtual account payment processed successfully"}

    except Exception:
        db.rollback()
        logger.exception("Error processing VA payment")
        return {"status": "error", "message": "Internal server error."}


def handle_outbound_transfer_webhook(db: Session, event_type: str, payment_data: Dict) -> Dict:
    """
    Processes OUTBOUND withdrawals from the platform to a user's bank.
    Handles 'transfer.success' and 'transfer.failed' events.
    """
    try:
        internal_reference = payment_data.get("reference")
        if not internal_reference:
            return {"status": "error", "message": "Missing transaction reference"}

        # Lock the transaction row before checking status to prevent double-refunds
        transaction = get_transaction_by_reference(db, reference=internal_reference, for_update=True)
        if not transaction:
            return {"status": "success", "message": "Unknown transaction reference."}

        # Idempotency Check: Is it still pending (0)?
        if transaction.status != 0:
            return {"status": "success", "message": "Duplicate event, already processed."}

        # --- A. TRANSFER SUCCESSFUL ---
        if event_type == "transfer.success":
            update_transaction(
                db,
                id=transaction.id,
                values={
                    'status': 1,
                    'meta_data': payment_data
                },
                commit=True
            )
            return {"status": "success", "message": "Withdrawal marked successful."}

        # --- B. TRANSFER FAILED (Auto-Refund Logic) ---
        elif event_type == "transfer.failed":
            locked_wallet = get_single_wallet_by_id(db=db, id=transaction.from_wallet_id, for_update=True)
            if not locked_wallet:
                return {"status": "error", "message": "Source wallet missing for refund."}

            refund_amount = Decimal(str(transaction.total_amount)).quantize(Decimal("0.01"))
            new_balance = Decimal(str(locked_wallet.balance)).quantize(Decimal("0.01")) + refund_amount

            update_wallet(
                db,
                id=locked_wallet.id,
                values={'balance': new_balance},
                commit=False
            )

            update_transaction(
                db,
                id=transaction.id,
                values={
                    'status': 2,
                    'meta_data': payment_data
                },
                commit=True
            )

            # Notify user (best-effort after commit)
            if transaction.from_user_id:
                try:
                    user = get_just_single_user_by_id(db, id=transaction.from_user_id)
                    if user:
                        recipient_name = (
                            user.profile.first_name
                            if getattr(user, "profile", None) and user.profile.first_name
                            else (user.username or "Valued Customer")
                        )
                        e_notification(
                            email=user.email,
                            title="Withdrawal Failed - Refunded",
                            sub_title=f"Your withdrawal of {transaction.amount:,.2f} failed.",
                            recipient_name=recipient_name,
                            msg=f"Your withdrawal of {transaction.amount:,.2f} to {transaction.external_bank_name} was rejected by the bank and has been refunded to your wallet. New balance: {new_balance:,.2f}."
                        )
                except Exception:
                    logger.exception("Failed to send withdrawal refund notification email")

            return {"status": "success", "message": "Transfer failed and wallet refunded."}

        return {"status": "success", "message": "Unhandled transfer event."}

    except Exception:
        db.rollback()
        logger.exception("Error processing transfer webhook")
        return {"status": "error", "message": "Internal server error."}