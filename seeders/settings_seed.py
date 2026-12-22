from sqlalchemy.orm import Session
from models.general_settings import create_general_setting, get_setting_by_name

DEFAULT_SETTINGS = [
    {"name": "project_closure_auto_sweep", "value": "true", "status": 1},
    {"name": "project_reuse_fresh_wallet", "value": "true", "status": 1},
    {"name": "invite_link_mode", "value": "single_use", "status": 1},
    {"name": "invite_link_expiry_hours", "value": "168", "status": 1},
    {"name": "guest_payout_fee_bearer", "value": "creator", "status": 1},
    {"name": "guest_payout_claim_expiry_hours", "value": "72", "status": 1},
    {"name": "guest_payout_max_amount", "value": "500000", "status": 1},
    {"name": "tax_mode", "value": "reporting", "status": 1},
    {"name": "tax_default_wht_rate", "value": "5.0", "status": 1},
    {"name": "tax_default_vat_rate", "value": "7.5", "status": 1},
    {"name": "poke_auto_invite_on_approve", "value": "true", "status": 1},
]


def run_settings_seeder(db: Session):
    """Idempotently seed default general_settings without overwriting admin-edited values."""
    created = 0
    for item in DEFAULT_SETTINGS:
        existing = get_setting_by_name(db=db, name=item["name"])
        if existing is None:
            create_general_setting(
                db=db,
                name=item["name"],
                value=item["value"],
                status=item["status"],
                commit=False,
            )
            created += 1
    db.flush()
    return {"status": True, "message": f"Settings seeder complete ({created} created)"}
