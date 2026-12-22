import os
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

os.environ.setdefault("CLEARDB_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("ACCESS_SECRET_KEY", "test-secret-key-for-unit-tests")
os.environ.setdefault("KORAPAY_SECRET_KEY", "test-korapay-secret")

from main import app
from seeders.settings_seed import DEFAULT_SETTINGS, run_settings_seeder
from modules.projects.lifecycle import (
    poke_project_role,
    respond_to_poke,
    complete_project,
    reuse_project,
    get_public_invite_preview,
    submit_guest_bank_details,
)
from modules.transactions.reporting import compute_tax_breakdown


class NewFeaturesTests(unittest.TestCase):
    def test_new_routes_registered(self):
        paths = {route.path for route in app.routes}
        expected = {
            "/projects/{project_id}/complete",
            "/projects/{project_id}/reuse",
            "/projects/{project_id}/poke",
            "/projects/{project_id}/pokes",
            "/projects/pokes/{poke_id}/respond",
            "/projects/{project_id}/guest-claims",
            "/teams/invites/accept-by-token",
            "/transactions/tags",
            "/transactions/summary",
            "/transactions/export",
            "/transactions/tax-summary",
            "/public/invites/{token}",
            "/public/claims/{token}",
            "/public/claims/{token}/bank-details",
        }
        self.assertTrue(expected.issubset(paths), f"Missing routes: {expected - paths}")

    def test_settings_seeder_is_idempotent(self):
        db = MagicMock()
        existing = {"tax_mode": object()}
        with (
            patch("seeders.settings_seed.get_setting_by_name", side_effect=lambda db, name: existing.get(name)),
            patch("seeders.settings_seed.create_general_setting") as mock_create,
        ):
            res = run_settings_seeder(db)
        self.assertTrue(res["status"])
        self.assertEqual(mock_create.call_count, len(DEFAULT_SETTINGS) - 1)

    def test_poke_rejects_own_project_and_filled_role(self):
        db = MagicMock()
        proj = SimpleNamespace(id=1, status=1, visibility=1, created_by=10, name="Concert")
        with patch("modules.projects.lifecycle.get_just_single_project_by_id", return_value=proj):
            res = poke_project_role(db, project_id=1, role_id=2, user_id=10)
        self.assertFalse(res["status"])
        self.assertIn("own project", res["message"].lower())

        filled_role = SimpleNamespace(id=2, name="Guitar", role_users=[SimpleNamespace(deleted_at=None, status=1)])
        team = SimpleNamespace(id=3, name="Band")
        with (
            patch("modules.projects.lifecycle.get_just_single_project_by_id", return_value=proj),
            patch("modules.projects.lifecycle._project_contains_role", return_value=(filled_role, team)),
        ):
            res = poke_project_role(db, project_id=1, role_id=2, user_id=20)
        self.assertFalse(res["status"])
        self.assertIn("already filled", res["message"].lower())

    def test_respond_to_poke_decline(self):
        db = MagicMock()
        poke = SimpleNamespace(id=5, project_id=1, role_id=2, user_id=20, status=0)
        proj = SimpleNamespace(id=1, created_by=10)
        with (
            patch("modules.projects.lifecycle.get_single_project_poke_by_id", return_value=poke),
            patch("modules.projects.lifecycle.get_just_single_project_by_id", return_value=proj),
            patch("modules.projects.lifecycle.update_project_poke") as mock_upd,
        ):
            res = respond_to_poke(db, poke_id=5, owner_user_id=10, action="decline")
        self.assertTrue(res["status"])
        mock_upd.assert_called_once_with(db=db, id=5, values={"status": 2})

    def test_complete_project_sweeps_leftover_balance(self):
        db = MagicMock()
        proj = SimpleNamespace(id=1, created_by=10, status=1, name="Live Show", tag="LIVE RECORDING")
        proj_wallet = SimpleNamespace(id=101, project_id=1, user_id=None, currency_id=1, balance=Decimal("250.00"))
        main_wallet = SimpleNamespace(id=102, project_id=None, user_id=10, currency_id=1, balance=Decimal("100.00"))

        wallet_query = MagicMock()
        wallet_query.filter.return_value.order_by.return_value.with_for_update.return_value.all.return_value = [proj_wallet, main_wallet]
        tx_query = MagicMock()
        tx_query.filter.return_value.first.return_value = None
        db.query.side_effect = [wallet_query, tx_query]

        with (
            patch("modules.projects.lifecycle.get_just_single_project_by_id", return_value=proj),
            patch("modules.projects.lifecycle.get_bool_setting", return_value=True),
            patch("modules.projects.lifecycle.update_wallet") as mock_upd_wallet,
            patch("modules.projects.lifecycle.create_transaction") as mock_create_tx,
            patch("modules.projects.lifecycle.update_project") as mock_upd_proj,
        ):
            res = complete_project(db, project_id=1, user_id=10)
        self.assertTrue(res["status"])
        self.assertEqual(res["data"]["swept_amount"], 250.0)
        self.assertEqual(res["data"]["new_main_wallet_balance"], 350.0)
        self.assertEqual(mock_upd_wallet.call_count, 2)
        mock_create_tx.assert_called_once()
        mock_upd_proj.assert_called_once_with(db=db, id=1, values={"status": 2}, commit=False)

    def test_reuse_project_creates_fresh_wallet_and_clones_roles(self):
        db = MagicMock()
        old_role = SimpleNamespace(name="Drummer", fee=Decimal("500.00"), description="Live", icon=None, deleted_at=None)
        old_team = SimpleNamespace(roles=[old_role])
        source = SimpleNamespace(
            id=1, created_by=10, currency_id=1, name="Show 1", description="Desc",
            start_date=None, end_date=None, total_fee=Decimal("1000.00"), visibility=1, tag="LIVE", teams=[old_team]
        )
        new_proj = SimpleNamespace(id=2, name="Show 2")
        new_team = SimpleNamespace(id=20)

        with (
            patch("modules.projects.lifecycle.get_just_single_project_by_id", return_value=source),
            patch("modules.projects.lifecycle.create_project", return_value=new_proj),
            patch("modules.projects.lifecycle.get_bool_setting", return_value=True),
            patch("modules.projects.lifecycle.create_wallet") as mock_wallet,
            patch("modules.projects.lifecycle.create_team", return_value=new_team),
            patch("modules.projects.lifecycle.create_project_team") as mock_pt,
            patch("modules.projects.lifecycle.create_role") as mock_role,
        ):
            res = reuse_project(db, source_project_id=1, user_id=10, payload={"name": "Show 2"})
        self.assertTrue(res["status"])
        mock_wallet.assert_called_once()
        self.assertEqual(mock_wallet.call_args.kwargs["balance"], Decimal("0.00"))
        mock_pt.assert_called_once()
        mock_role.assert_called_once()
        self.assertEqual(mock_role.call_args.kwargs["name"], "Drummer")

    def test_public_invite_preview_returns_sanitized_data(self):
        db = MagicMock()
        invite = SimpleNamespace(
            token="abc123",
            sent_by=1,
            team=SimpleNamespace(name="Studio Team", description="Recording"),
            role=SimpleNamespace(name="Engineer", fee=Decimal("2000.00")),
            message="Join us!",
            status=0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=2),
        )
        sender = SimpleNamespace(username="creator1", profile=SimpleNamespace(first_name="Sam", last_name="Lee"))
        with (
            patch("modules.projects.lifecycle.get_invite_by_token", return_value=invite),
            patch("modules.projects.lifecycle.get_just_single_user_by_id", return_value=sender),
            patch("modules.projects.lifecycle.get_setting_value", return_value="single_use"),
        ):
            res = get_public_invite_preview(db, token="abc123")
        self.assertTrue(res["status"])
        self.assertEqual(res["data"]["creator_name"], "Sam Lee")
        self.assertFalse(res["data"]["is_expired"])
        self.assertEqual(res["data"]["invite_mode"], "single_use")

    def test_submit_guest_bank_details_verifies_account(self):
        db = MagicMock()
        claim = SimpleNamespace(
            id=9, claim_token="tok", status=0,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=10),
        )
        with (
            patch("modules.projects.lifecycle.get_guest_claim_by_token", return_value=claim),
            patch("modules.projects.lifecycle.resolve_bank_account", return_value={
                "status": True, "status_code": 200,
                "data": {"status": True, "data": {"account_name": "JOHN DOE", "bank_name": "Wema Bank"}},
            }),
            patch("modules.projects.lifecycle.update_guest_payout_claim") as mock_upd,
        ):
            res = submit_guest_bank_details(db, token="tok", bank_code="035", bank_name="Wema", account_number="0123456789")
        self.assertTrue(res["status"])
        self.assertEqual(mock_upd.call_args.kwargs["values"]["account_name"], "JOHN DOE")
        self.assertEqual(mock_upd.call_args.kwargs["values"]["status"], 1)

    def test_compute_tax_breakdown_respects_settings(self):
        db = MagicMock()
        with (
            patch("modules.transactions.reporting.get_setting_value", return_value="reporting"),
            patch("modules.transactions.reporting.get_decimal_setting", return_value=Decimal("5.0")),
        ):
            res = compute_tax_breakdown(db, Decimal("1000.00"), tax_type="wht")
        self.assertEqual(res["tax_amount"], Decimal("50.00"))
        self.assertEqual(res["net_amount"], Decimal("950.00"))

        with patch("modules.transactions.reporting.get_setting_value", return_value="disabled"):
            res = compute_tax_breakdown(db, Decimal("1000.00"), tax_type="wht")
        self.assertIsNone(res["tax_type"])
        self.assertEqual(res["tax_amount"], Decimal("0.00"))
        self.assertEqual(res["net_amount"], Decimal("1000.00"))


if __name__ == "__main__":
    unittest.main()
