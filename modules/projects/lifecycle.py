import logging
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Any

from fastapi_pagination.ext.sqlalchemy import paginate
from sqlalchemy.orm import Session

from models.activities import create_activity
from models.general_settings import get_bool_setting, get_int_setting, get_setting_value
from models.guest_payout_claims import (
    create_guest_payout_claim,
    get_guest_claim_by_token,
    get_guest_claims_by_project,
    update_guest_payout_claim,
)
from models.invites import create_invite, get_invite_by_token, update_invite
from models.project_pokes import (
    create_project_poke,
    get_project_pokes,
    get_single_project_poke_by_id,
    has_pending_poke,
    update_project_poke,
)
from models.projects import create_project, get_just_single_project_by_id, update_project
from models.projects_teams import create_project_team, get_teams_by_project
from models.roles import create_role, get_just_single_role_by_id
from models.roles_users import check_user_has_role
from models.teams import create_team, get_just_single_team_by_id
from models.transactions import Transaction, create_transaction
from models.users import get_just_single_user_by_id
from models.wallets import Wallet, create_wallet, update_wallet
from modules.external.korapay import get_bank_list, resolve_bank_account
from modules.projects.manage import _assign_or_restore_role_user, _dispatch_email, accept_invite
from modules.utils.tools import generate_transaction_reference, process_date_string

logger = logging.getLogger(__name__)
TWO_PLACES = Decimal("0.01")


def _to_dec(val) -> Decimal:
    return Decimal(str(val if val is not None else "0.00")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _is_expired(expires_at) -> bool:
    if expires_at is None:
        return False
    now = datetime.now(timezone.utc)
    if expires_at.tzinfo is None:
        return now.replace(tzinfo=None) > expires_at
    return now > expires_at


def _project_contains_role(db: Session, project_id: int, role_id: int):
    role = get_just_single_role_by_id(db=db, id=role_id)
    if role is None or role.deleted_at is not None or role.status != 1:
        return None, None
    team_ids = [pt.team_id for pt in get_teams_by_project(db=db, project_id=project_id)]
    if role.team_id not in team_ids:
        return None, None
    team = get_just_single_team_by_id(db=db, team_id=role.team_id)
    if team is None or team.deleted_at is not None or team.status != 1:
        return None, None
    return role, team


# =====================================================================
# #5 POKE / EXPRESS INTEREST ON OPEN ROLES
# =====================================================================
def poke_project_role(db: Session, project_id: int, role_id: int, user_id: int, message: str = None, background_tasks=None):
    project = get_just_single_project_by_id(db=db, id=project_id)
    if project is None or project.status != 1:
        return {"status": False, "message": "Active project not found", "data": None}
    if project.visibility == 0:
        return {"status": False, "message": "Cannot poke a private project", "data": None}
    if project.created_by == user_id:
        return {"status": False, "message": "You cannot poke your own project", "data": None}

    role, team = _project_contains_role(db=db, project_id=project_id, role_id=role_id)
    if role is None:
        return {"status": False, "message": "Role not found on this project", "data": None}

    # Only unfilled roles can be poked
    active_members = [ru for ru in (role.role_users or []) if ru.deleted_at is None and ru.status == 1]
    if active_members:
        return {"status": False, "message": "This role is already filled", "data": None}

    if has_pending_poke(db=db, project_id=project_id, role_id=role_id, user_id=user_id):
        return {"status": False, "message": "You have already expressed interest in this role", "data": None}

    poke = create_project_poke(
        db=db, project_id=project_id, role_id=role_id, user_id=user_id, message=message, status=0
    )

    poker = get_just_single_user_by_id(db=db, id=user_id)
    owner = get_just_single_user_by_id(db=db, id=project.created_by)
    poker_label = (poker.username or poker.email) if poker else f"User {user_id}"

    create_activity(
        db=db,
        user_id=project.created_by,
        action="project_poke",
        description=f"{poker_label} expressed interest in role '{role.name}' on project '{project.name}'",
    )

    if owner and owner.email:
        _dispatch_email(
            background_tasks,
            email=owner.email,
            title="New Interest on Your Project",
            sub_title=f"{poker_label} poked the {role.name} role",
            recipient_name=owner.username or "Creator",
            msg=f"{poker_label} expressed interest in '{role.name}' on '{project.name}'. Log in to invite or decline.",
        )

    return {"status": True, "message": "Interest submitted successfully", "data": poke}


def list_project_pokes(db: Session, project_id: int, user_id: int, status: int = None):
    project = get_just_single_project_by_id(db=db, id=project_id)
    if project is None:
        return None, "Project not found"
    if project.created_by != user_id:
        return None, "Only project creator can view pokes"
    filters = {}
    if status is not None:
        filters["status"] = status
    return paginate(get_project_pokes(db=db, project_id=project_id, filters=filters)), None


def respond_to_poke(db: Session, poke_id: int, owner_user_id: int, action: str, background_tasks=None):
    poke = get_single_project_poke_by_id(db=db, id=poke_id)
    if poke is None:
        return {"status": False, "message": "Poke not found", "data": None}
    project = get_just_single_project_by_id(db=db, id=poke.project_id)
    if project is None or project.created_by != owner_user_id:
        return {"status": False, "message": "Unauthorized: only project creator can respond to pokes", "data": None}
    if poke.status != 0:
        return {"status": False, "message": "Poke has already been processed", "data": None}

    if action == "decline":
        update_project_poke(db=db, id=poke.id, values={"status": 2})
        return {"status": True, "message": "Poke declined", "data": get_single_project_poke_by_id(db=db, id=poke.id)}

    # Approve path: configurable via general_settings['poke_auto_invite_on_approve']
    role, team = _project_contains_role(db=db, project_id=project.id, role_id=poke.role_id)
    if role is None:
        return {"status": False, "message": "Role is no longer available on this project", "data": None}

    poker = get_just_single_user_by_id(db=db, id=poke.user_id)
    if poker is None:
        return {"status": False, "message": "User not found", "data": None}

    auto_invite = get_bool_setting(db, "poke_auto_invite_on_approve", default=True)
    if auto_invite:
        expiry_hours = get_int_setting(db, "invite_link_expiry_hours", default=168)
        expires_at = datetime.now(timezone.utc) + timedelta(hours=expiry_hours)
        create_invite(
            db=db,
            team_id=team.id,
            role_id=role.id,
            email=poker.email,
            sent_by=owner_user_id,
            full_name=poker.username,
            message=f"Invitation approved from your interest in {project.name}",
            user_id=poker.id,
            status=0,
            expires_at=expires_at,
        )
        _dispatch_email(
            background_tasks,
            email=poker.email,
            title="You've Been Invited!",
            sub_title=f"Approved for {role.name} on {project.name}",
            recipient_name=poker.username or poker.email,
            msg=f"The creator of '{project.name}' approved your interest for '{role.name}'. Log in to accept your invitation.",
        )
    else:
        if not check_user_has_role(db=db, user_id=poker.id, role_id=role.id):
            _assign_or_restore_role_user(db=db, user_id=poker.id, role_id=role.id)

    update_project_poke(db=db, id=poke.id, values={"status": 1})
    return {"status": True, "message": "Poke approved", "data": get_single_project_poke_by_id(db=db, id=poke.id)}


# =====================================================================
# #10 PROJECT CLOSURE & AUTOMATIC BALANCE SWEEP
# =====================================================================
def complete_project(db: Session, project_id: int, user_id: int):
    project = get_just_single_project_by_id(db=db, id=project_id)
    if project is None:
        return {"status": False, "message": "Project not found", "data": None}
    if project.created_by != user_id:
        return {"status": False, "message": "Only project creator can complete this project", "data": None}
    if project.status == 2:
        return {"status": False, "message": "Project is already completed", "data": None}

    wallets = (
        db.query(Wallet)
        .filter(
            (Wallet.project_id == project_id) | (Wallet.user_id == user_id),
            Wallet.deleted_at.is_(None),
        )
        .order_by(Wallet.id.asc())
        .with_for_update()
        .all()
    )
    project_wallet = next((w for w in wallets if w.project_id == project_id), None)
    main_wallet = next((w for w in wallets if w.user_id == user_id), None)

    swept_amount = Decimal("0.00")
    new_main_balance = _to_dec(main_wallet.balance) if main_wallet else Decimal("0.00")

    if project_wallet is not None:
        # Block closure while outbound payouts are still in flight
        pending_payout = (
            db.query(Transaction.id)
            .filter(
                Transaction.from_wallet_id == project_wallet.id,
                Transaction.status == 0,
                Transaction.deleted_at.is_(None),
            )
            .first()
        )
        if pending_payout is not None:
            return {
                "status": False,
                "message": "Cannot complete project while outbound payouts are pending",
                "data": None,
            }

        auto_sweep = get_bool_setting(db, "project_closure_auto_sweep", default=True)
        proj_balance = _to_dec(project_wallet.balance)
        if auto_sweep and proj_balance > Decimal("0.00"):
            if main_wallet is None:
                return {"status": False, "message": "Creator main wallet not found for balance sweep", "data": None}
            if project_wallet.currency_id != main_wallet.currency_id:
                return {"status": False, "message": "Currency mismatch between project and main wallet", "data": None}

            swept_amount = proj_balance
            main_prev = _to_dec(main_wallet.balance)
            new_main_balance = main_prev + swept_amount

            update_wallet(db, id=project_wallet.id, values={"balance": Decimal("0.00"), "status": 0}, commit=False)
            update_wallet(db, id=main_wallet.id, values={"balance": new_main_balance}, commit=False)

            create_transaction(
                db=db,
                transaction_type="wallet_transfer",
                reference=generate_transaction_reference(tran_type="wallet_transfer"),
                amount=swept_amount,
                total_amount=swept_amount,
                values={
                    "from_user_id": None,
                    "to_user_id": user_id,
                    "from_wallet_id": project_wallet.id,
                    "to_wallet_id": main_wallet.id,
                    "project_id": project.id,
                    "tag": project.tag,
                    "narration": f"Project closure balance sweep — {project.name}",
                    "from_wallet_previous_balance": proj_balance,
                    "from_wallet_new_balance": Decimal("0.00"),
                    "to_wallet_previous_balance": main_prev,
                    "to_wallet_new_balance": new_main_balance,
                    "status": 1,
                },
                commit=False,
            )
        else:
            update_wallet(db, id=project_wallet.id, values={"status": 0}, commit=False)

    update_project(db=db, id=project.id, values={"status": 2}, commit=False)
    return {
        "status": True,
        "message": "Project completed successfully",
        "data": {
            "project_id": project.id,
            "status": 2,
            "swept_amount": float(swept_amount),
            "new_main_wallet_balance": float(new_main_balance),
        },
    }


# =====================================================================
# #9 REUSE / CLONE COMPLETED PROJECT (RECURRING PROJECTS)
# =====================================================================
def reuse_project(db: Session, source_project_id: int, user_id: int, payload: Dict[str, Any], background_tasks=None):
    source = get_just_single_project_by_id(db=db, id=source_project_id)
    if source is None:
        return {"status": False, "message": "Source project not found", "data": None}
    if source.created_by != user_id:
        return {"status": False, "message": "Only project creator can reuse this project", "data": None}

    new_name = payload.get("name") or f"{source.name} (Copy)"
    new_description = payload.get("description") if payload.get("description") is not None else source.description
    new_start = process_date_string(payload["start_date"]) if payload.get("start_date") else source.start_date
    new_end = process_date_string(payload["end_date"]) if payload.get("end_date") else source.end_date
    new_fee = payload.get("total_fee") if payload.get("total_fee") is not None else (float(source.total_fee) if source.total_fee is not None else 0.0)
    new_visibility = payload.get("visibility") if payload.get("visibility") is not None else source.visibility
    new_tag = payload.get("tag") if payload.get("tag") is not None else source.tag

    new_project = create_project(
        db=db,
        currency_id=source.currency_id,
        name=new_name,
        start_date=new_start,
        end_date=new_end,
        created_by=user_id,
        total_fee=new_fee,
        description=new_description,
        visibility=new_visibility,
        tag=new_tag,
        status=1,
    )

    # Always provision a fresh ₦0 wallet when configured (default: true)
    if get_bool_setting(db, "project_reuse_fresh_wallet", default=True):
        create_wallet(db=db, currency_id=source.currency_id, project_id=new_project.id, balance=Decimal("0.00"), status=1)

    # Clone team + roles (using caller overrides if provided)
    override_roles = payload.get("roles")
    new_team = create_team(
        db=db,
        name=f"{new_name} Team",
        created_by=user_id,
        values={"description": new_description, "status": 1},
    )
    create_project_team(db=db, project_id=new_project.id, team_id=new_team.id, created_by=user_id)

    created_roles = []
    if override_roles:
        for r in override_roles:
            created_roles.append(
                create_role(
                    db=db,
                    team_id=new_team.id,
                    name=r["name"],
                    fee=r.get("fee", 0.0),
                    description=r.get("description"),
                    icon=r.get("icon"),
                    status=1,
                )
            )
    else:
        for old_team in source.teams or []:
            for old_role in old_team.roles or []:
                if old_role.deleted_at is None:
                    created_roles.append(
                        create_role(
                            db=db,
                            team_id=new_team.id,
                            name=old_role.name,
                            fee=float(old_role.fee) if old_role.fee is not None else 0.0,
                            description=old_role.description,
                            icon=old_role.icon,
                            status=1,
                        )
                    )

    # Optionally re-invite carried-over users onto matching cloned roles
    carry_ids = set(payload.get("carry_over_user_ids") or [])
    if carry_ids and created_roles:
        expiry_hours = get_int_setting(db, "invite_link_expiry_hours", default=168)
        expires_at = datetime.now(timezone.utc) + timedelta(hours=expiry_hours)
        default_role = created_roles[0]
        for uid in carry_ids:
            if uid == user_id:
                continue
            member = get_just_single_user_by_id(db=db, id=uid)
            if member and member.email:
                create_invite(
                    db=db,
                    team_id=new_team.id,
                    role_id=default_role.id,
                    email=member.email,
                    sent_by=user_id,
                    full_name=member.username,
                    message=f"You have been re-invited to recurring project '{new_name}'.",
                    user_id=member.id,
                    status=0,
                    expires_at=expires_at,
                )
                _dispatch_email(
                    background_tasks,
                    email=member.email,
                    title="Project Re-Invitation",
                    sub_title=f"Invited back for {new_name}",
                    recipient_name=member.username or member.email,
                    msg=f"You have been invited to join '{new_name}'. Log in to accept.",
                )

    db.expire(new_project, ["teams"])
    return {"status": True, "message": "Project cloned successfully", "data": new_project}


# =====================================================================
# #11 PUBLIC INVITE PREVIEW & ACCEPT BY TOKEN
# =====================================================================
def get_public_invite_preview(db: Session, token: str):
    invite = get_invite_by_token(db=db, token=token)
    if invite is None:
        return {"status": False, "message": "Invite not found", "data": None}

    sender = get_just_single_user_by_id(db=db, id=invite.sent_by)
    creator_name = (
        f"{sender.profile.first_name} {sender.profile.last_name}".strip()
        if sender and getattr(sender, "profile", None) and (sender.profile.first_name or sender.profile.last_name)
        else (sender.username if sender else "Geeg User")
    )

    project_name = invite.team.name if invite.team else None
    project_description = invite.team.description if invite.team else None
    expired = _is_expired(invite.expires_at)

    return {
        "status": True,
        "message": "Success",
        "data": {
            "token": invite.token,
            "invite_mode": get_setting_value(db, "invite_link_mode", default="single_use"),
            "team_name": invite.team.name if invite.team else None,
            "project_name": project_name,
            "project_description": project_description,
            "creator_name": creator_name,
            "role_name": invite.role.name if invite.role else None,
            "role_fee": float(invite.role.fee) if invite.role and invite.role.fee is not None else None,
            "message": invite.message,
            "status": invite.status,
            "is_expired": expired,
            "expires_at": invite.expires_at.isoformat() if invite.expires_at else None,
        },
    }


def accept_invite_by_token(db: Session, token: str, user_id: int, background_tasks=None):
    invite = get_invite_by_token(db=db, token=token)
    if invite is None:
        return {"status": False, "message": "Invite not found"}
    if _is_expired(invite.expires_at):
        return {"status": False, "message": "Invite link has expired"}
    return accept_invite(db=db, invite_id=invite.id, user_id=user_id, background_tasks=background_tasks)


# =====================================================================
# #6 GUEST PAYOUT CLAIMS (NO APP DOWNLOAD REQUIRED)
# =====================================================================
def create_guest_claim(
    db: Session,
    project_id: int,
    team_id: int,
    role_id: int,
    user_id: int,
    guest_name: str = None,
    guest_email: str = None,
    guest_phone: str = None,
):
    project = get_just_single_project_by_id(db=db, id=project_id)
    if project is None:
        return {"status": False, "message": "Project not found", "data": None}
    if project.created_by != user_id:
        return {"status": False, "message": "Only project creator can create guest payout links", "data": None}

    role, team = _project_contains_role(db=db, project_id=project_id, role_id=role_id)
    if role is None or team.id != team_id:
        return {"status": False, "message": "Role not found on the specified project team", "data": None}

    expiry_hours = get_int_setting(db, "guest_payout_claim_expiry_hours", default=72)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=expiry_hours)
    claim_token = secrets.token_urlsafe(24)

    claim = create_guest_payout_claim(
        db=db,
        project_id=project_id,
        team_id=team_id,
        role_id=role_id,
        created_by=user_id,
        claim_token=claim_token,
        guest_name=guest_name,
        guest_email=guest_email,
        guest_phone=guest_phone,
        expires_at=expires_at,
        status=0,
    )
    return {"status": True, "message": "Guest payout link created", "data": claim}


def list_guest_claims_for_project(db: Session, project_id: int, user_id: int):
    project = get_just_single_project_by_id(db=db, id=project_id)
    if project is None:
        return None, "Project not found"
    if project.created_by != user_id:
        return None, "Only project creator can view guest payout claims"
    return paginate(get_guest_claims_by_project(db=db, project_id=project_id)), None


def get_public_claim_preview(db: Session, token: str):
    claim = get_guest_claim_by_token(db=db, claim_token=token)
    if claim is None:
        return {"status": False, "message": "Claim link not found", "data": None}

    project = get_just_single_project_by_id(db=db, id=claim.project_id)
    role = get_just_single_role_by_id(db=db, id=claim.role_id)
    owner = get_just_single_user_by_id(db=db, id=claim.created_by)
    banks_res = get_bank_list()
    banks = banks_res.get("data", {}).get("data", []) if isinstance(banks_res.get("data"), dict) else []

    return {
        "status": True,
        "message": "Success",
        "data": {
            "claim_token": claim.claim_token,
            "project_name": project.name if project else None,
            "creator_name": (owner.username or owner.email) if owner else None,
            "role_name": role.name if role else None,
            "role_fee": float(role.fee) if role and role.fee is not None else None,
            "guest_name": claim.guest_name,
            "status": claim.status,
            "is_expired": _is_expired(claim.expires_at),
            "fee_bearer": get_setting_value(db, "guest_payout_fee_bearer", default="creator"),
            "banks": banks,
        },
    }


def submit_guest_bank_details(
    db: Session,
    token: str,
    bank_code: str,
    bank_name: str,
    account_number: str,
    guest_name: str = None,
    guest_email: str = None,
    guest_phone: str = None,
):
    claim = get_guest_claim_by_token(db=db, claim_token=token, for_update=True)
    if claim is None:
        return {"status": False, "message": "Claim link not found", "data": None}
    if _is_expired(claim.expires_at):
        update_guest_payout_claim(db=db, id=claim.id, values={"status": 3})
        return {"status": False, "message": "Claim link has expired", "data": None}
    if claim.status == 2:
        return {"status": False, "message": "This payout has already been completed", "data": None}

    resolved = resolve_bank_account(bank_code=bank_code, account_number=account_number)
    if not resolved.get("status") or resolved.get("status_code", 500) >= 400 or not isinstance(resolved.get("data"), dict):
        return {"status": False, "message": "Could not verify bank account details", "data": None}

    kora_data = resolved["data"].get("data") or {}
    if resolved["data"].get("status") is False or not kora_data.get("account_name"):
        return {"status": False, "message": resolved["data"].get("message", "Invalid bank account"), "data": None}

    update_values = {
        "bank_code": bank_code,
        "bank_name": kora_data.get("bank_name") or bank_name,
        "account_number": account_number,
        "account_name": kora_data["account_name"],
        "status": 1,  # ready_for_payout
    }
    if guest_name:
        update_values["guest_name"] = guest_name
    if guest_email:
        update_values["guest_email"] = guest_email
    if guest_phone:
        update_values["guest_phone"] = guest_phone

    update_guest_payout_claim(db=db, id=claim.id, values=update_values)
    updated = get_guest_claim_by_token(db=db, claim_token=token)
    return {"status": True, "message": "Bank details verified and saved", "data": updated}
