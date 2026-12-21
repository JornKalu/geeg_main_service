import os
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

os.environ.setdefault("CLEARDB_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("ACCESS_SECRET_KEY", "test-secret-key-for-unit-tests")
os.environ.setdefault("KORAPAY_SECRET_KEY", "test-korapay-secret")

from fastapi.testclient import TestClient

from main import app
from modules.utils.auth import check_if_time_as_pass_now, get_next_few_minutes
from modules.utils.tools import generate_va_reference
from modules.transactions.wallet import (
    _parse_positive_amount,
    process_wallet_to_wallet_transfer,
    process_bulk_wallet_to_wallet_transfer,
)
from modules.transactions.bank import process_external_bank_transfer
from modules.transactions.hook import handle_outbound_transfer_webhook
from modules.projects.manage import (
    update_existing_project,
    delete_existing_project,
    insert_new_milestone,
    retrieve_single_invite,
)


class SecurityAndReliabilityTests(unittest.TestCase):
    def test_va_reference_has_delimiter(self):
        ref = generate_va_reference(wallet_id=42)
        parts = ref.split("_")
        self.assertEqual(len(parts), 4)
        self.assertEqual(parts[0], "VA")
        self.assertEqual(parts[1], "WLT")
        self.assertEqual(parts[2], "42")

    def test_parse_positive_amount_rejects_non_finite_and_non_positive(self):
        self.assertIsNone(_parse_positive_amount(0))
        self.assertIsNone(_parse_positive_amount(-5))
        self.assertIsNone(_parse_positive_amount(float("nan")))
        self.assertIsNone(_parse_positive_amount(float("inf")))
        self.assertIsNone(_parse_positive_amount(True))
        self.assertEqual(_parse_positive_amount(10.125), Decimal("10.13"))

    def test_self_transfer_rejected(self):
        db = MagicMock()
        res = process_wallet_to_wallet_transfer(db, from_user_id=1, to_user_id=1, amount=100)
        self.assertFalse(res["status"])
        self.assertIn("own wallet", res["message"].lower())

    def test_bulk_transfer_accumulates_duplicate_recipients(self):
        sender = SimpleNamespace(id=1, user_id=10, currency_id=1, balance=Decimal("100.00"), status=1)
        receiver = SimpleNamespace(id=2, user_id=20, currency_id=1, balance=Decimal("5.00"), status=1)
        db = MagicMock()
        updated_balances = {}

        def fake_update_wallet(_db, id, values, commit=False):
            updated_balances[id] = values["balance"]
            return True

        with (
            patch("modules.transactions.wallet._lock_wallets_by_user_ids", return_value={10: sender, 20: receiver}),
            patch("modules.transactions.wallet.update_wallet", side_effect=fake_update_wallet),
            patch("modules.transactions.wallet.create_transaction", side_effect=lambda **kw: SimpleNamespace(**kw)),
        ):
            res = process_bulk_wallet_to_wallet_transfer(
                db,
                from_user_id=10,
                transfers=[
                    {"to_user_id": 20, "amount": 20.0},
                    {"to_user_id": 20, "amount": 30.0},
                ],
            )
        self.assertTrue(res["status"])
        self.assertEqual(updated_balances[1], Decimal("50.00"))
        self.assertEqual(updated_balances[2], Decimal("55.00"))

    def test_bank_transfer_timeout_does_not_refund(self):
        bank = SimpleNamespace(
            id=5, user_id=1, status=1, bank_code="035",
            account_number="0123456789", bank_name="Wema", account_name="Jane Doe"
        )
        wallet = SimpleNamespace(id=7, user_id=1, status=1, balance=Decimal("500.00"))
        tx = SimpleNamespace(id=99, status=0, total_amount=Decimal("100.00"))
        db = MagicMock()

        with (
            patch("modules.transactions.bank.get_just_single_bank_account_by_id", return_value=bank),
            patch("modules.transactions.bank.get_wallet_by_user_id", return_value=wallet),
            patch("modules.transactions.bank.update_wallet") as mock_update_wallet,
            patch("modules.transactions.bank.create_transaction", return_value=tx),
            patch("modules.transactions.bank.payout_bank_transfer", return_value={"status": False, "network_error": True, "status_code": 0, "message": "timeout"}),
        ):
            res = process_external_bank_transfer(db, user_id=1, user_email="j@example.com", bank_account_id=5, amount=100.0)
        self.assertTrue(res["status"])
        self.assertEqual(mock_update_wallet.call_count, 1)  # Only initial debit, NO refund

    def test_bank_transfer_rejection_refunds_and_marks_failed(self):
        bank = SimpleNamespace(
            id=5, user_id=1, status=1, bank_code="035",
            account_number="0123456789", bank_name="Wema", account_name="Jane Doe"
        )
        wallet = SimpleNamespace(id=7, user_id=1, status=1, balance=Decimal("500.00"))
        tx = SimpleNamespace(id=99, status=0, total_amount=Decimal("100.00"))
        db = MagicMock()

        with (
            patch("modules.transactions.bank.get_just_single_bank_account_by_id", return_value=bank),
            patch("modules.transactions.bank.get_wallet_by_user_id", return_value=wallet),
            patch("modules.transactions.bank.get_single_transaction_by_id", return_value=tx),
            patch("modules.transactions.bank.update_wallet") as mock_update_wallet,
            patch("modules.transactions.bank.create_transaction", return_value=tx),
            patch("modules.transactions.bank.update_transaction") as mock_update_tx,
            patch("modules.transactions.bank.payout_bank_transfer", return_value={"status": True, "status_code": 400, "data": {"status": False, "message": "Blocked"}}),
        ):
            res = process_external_bank_transfer(db, user_id=1, user_email="j@example.com", bank_account_id=5, amount=100.0)
        self.assertFalse(res["status"])
        self.assertEqual(res["message"], "Blocked")
        self.assertEqual(mock_update_wallet.call_count, 2)  # Debit + refund
        mock_update_tx.assert_called_once()
        self.assertEqual(mock_update_tx.call_args.kwargs["values"]["status"], 2)

    def test_failed_transfer_webhook_uses_profile_first_name(self):
        tx = SimpleNamespace(id=1, status=0, from_wallet_id=7, from_user_id=1, total_amount=Decimal("50.00"), amount=Decimal("50.00"), external_bank_name="Wema")
        wallet = SimpleNamespace(id=7, balance=Decimal("100.00"))
        user = SimpleNamespace(email="u@example.com", username="u1", profile=SimpleNamespace(first_name="Ada"))
        db = MagicMock()

        with (
            patch("modules.transactions.hook.get_transaction_by_reference", return_value=tx),
            patch("modules.transactions.hook.get_single_wallet_by_id", return_value=wallet),
            patch("modules.transactions.hook.update_wallet"),
            patch("modules.transactions.hook.update_transaction"),
            patch("modules.transactions.hook.get_just_single_user_by_id", return_value=user),
            patch("modules.transactions.hook.e_notification") as mock_email,
        ):
            res = handle_outbound_transfer_webhook(db, "transfer.failed", {"reference": "EXT_1"})
        self.assertEqual(res["status"], "success")
        self.assertEqual(mock_email.call_args.kwargs["recipient_name"], "Ada")

    def test_otp_expiry_parses_iso_and_datetime(self):
        future_str = get_next_few_minutes(10)
        self.assertFalse(check_if_time_as_pass_now(future_str))
        past_dt = datetime.now() - timedelta(minutes=10)
        self.assertTrue(check_if_time_as_pass_now(past_dt))
        self.assertTrue(check_if_time_as_pass_now(None))

    def test_project_milestone_invite_idor_guards(self):
        project = SimpleNamespace(id=10, created_by=1)
        invite = SimpleNamespace(id=3, sent_by=1, email="owner@example.com")
        db = MagicMock()

        with patch("modules.projects.manage.get_just_single_project_by_id", return_value=project):
            self.assertFalse(update_existing_project(db, id=10, values={"name": "hack"}, user_id=2)["status"])
            self.assertFalse(delete_existing_project(db, id=10, user_id=2)["status"])
            self.assertFalse(insert_new_milestone(db, project_id=10, name="m", created_by=2, rank=1, start_date="2026-01-01", end_date="2026-01-02")["status"])

        with patch("modules.projects.manage.get_single_invite_by_id", return_value=invite):
            self.assertFalse(retrieve_single_invite(db, id=3, user_id=2, user_email="attacker@example.com")["status"])
            self.assertTrue(retrieve_single_invite(db, id=3, user_id=2, user_email="OWNER@example.com")["status"])

    def test_request_validation_error_returns_422(self):
        client = TestClient(app)
        resp = client.post("/auth/login", json={})
        self.assertEqual(resp.status_code, 422)


if __name__ == "__main__":
    unittest.main()
