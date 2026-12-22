from typing import Dict
from sqlalchemy import Column, String, BigInteger, SmallInteger, DateTime, ForeignKey, desc
from sqlalchemy.orm import Session
from sqlalchemy.sql import func
from database.db import Base, get_laravel_datetime


class GuestPayoutClaim(Base):
    __tablename__ = "guest_payout_claims"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    project_id = Column(BigInteger, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    team_id = Column(BigInteger, ForeignKey("teams.id", ondelete="CASCADE"), nullable=False)
    role_id = Column(BigInteger, ForeignKey("roles.id", ondelete="CASCADE"), nullable=False)
    created_by = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    claim_token = Column(String(100), nullable=False, unique=True)
    guest_name = Column(String(150), nullable=True)
    guest_email = Column(String(255), nullable=True)
    guest_phone = Column(String(50), nullable=True)
    bank_code = Column(String(50), nullable=True)
    bank_name = Column(String(100), nullable=True)
    account_number = Column(String(50), nullable=True)
    account_name = Column(String(150), nullable=True)
    status = Column(SmallInteger, default=0)  # 0=awaiting_details, 1=ready_for_payout, 2=paid, 3=expired
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True), nullable=True)


def create_guest_payout_claim(
    db: Session,
    project_id: int,
    team_id: int,
    role_id: int,
    created_by: int,
    claim_token: str,
    guest_name: str = None,
    guest_email: str = None,
    guest_phone: str = None,
    expires_at=None,
    status: int = 0,
    commit: bool = False,
):
    now = get_laravel_datetime()
    claim = GuestPayoutClaim(
        project_id=project_id,
        team_id=team_id,
        role_id=role_id,
        created_by=created_by,
        claim_token=claim_token,
        guest_name=guest_name,
        guest_email=guest_email,
        guest_phone=guest_phone,
        expires_at=expires_at,
        status=status,
        created_at=now,
        updated_at=now,
    )
    db.add(claim)
    if not commit:
        db.flush()
    else:
        db.commit()
        db.refresh(claim)
    return claim


def update_guest_payout_claim(db: Session, id: int, values: Dict = None, commit: bool = False):
    update_values = dict(values) if values else {}
    update_values["updated_at"] = get_laravel_datetime()
    db.query(GuestPayoutClaim).filter_by(id=id).update(update_values)
    if not commit:
        db.flush()
    else:
        db.commit()
    return True


def get_guest_claim_by_token(db: Session, claim_token: str, for_update: bool = False):
    query = db.query(GuestPayoutClaim).filter_by(claim_token=claim_token, deleted_at=None)
    if for_update:
        query = query.with_for_update()
    return query.first()


def get_guest_claim_by_id(db: Session, id: int, for_update: bool = False):
    query = db.query(GuestPayoutClaim).filter_by(id=id, deleted_at=None)
    if for_update:
        query = query.with_for_update()
    return query.first()


def get_guest_claims_by_project(db: Session, project_id: int):
    return (
        db.query(GuestPayoutClaim)
        .filter(GuestPayoutClaim.project_id == project_id, GuestPayoutClaim.deleted_at.is_(None))
        .order_by(desc(GuestPayoutClaim.created_at))
    )
