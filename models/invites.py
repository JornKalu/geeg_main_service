import secrets
from typing import Dict
from sqlalchemy import Column, String, BigInteger, Text, DateTime, desc, SmallInteger
from sqlalchemy.orm import Session, joinedload, selectinload, relationship
from sqlalchemy.sql import func
from sqlalchemy.sql.schema import ForeignKey
from database.db import Base, get_laravel_datetime


class Invite(Base):
    __tablename__ = "invites"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id"), nullable=True) # Null if the person isn't a user yet
    team_id = Column(BigInteger, ForeignKey("teams.id"), nullable=False)
    role_id = Column(BigInteger, ForeignKey("roles.id"), nullable=False)
    email = Column(String(255), nullable=False)
    full_name = Column(String(150), nullable=True)
    message = Column(Text, nullable=True)
    token = Column(String(100), nullable=True, unique=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(SmallInteger, default=0) # 0=pending, 1=accepted, 2=rejected
    sent_by = Column(BigInteger, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    team = relationship("Team", back_populates="invites")

    role = relationship(
        "Role",
        back_populates="invites"
    )


def create_invite(db: Session, team_id: int, role_id: int, email: str, sent_by: int, full_name: str = None, message: str = None, user_id: int = None, status: int = 0, token: str = None, expires_at=None, commit: bool = False):
    invite = Invite(
        user_id=user_id,
        team_id=team_id,
        role_id=role_id,
        email=email,
        full_name=full_name,
        message=message,
        token=token or secrets.token_urlsafe(24),
        expires_at=expires_at,
        status=status,
        sent_by=sent_by,
        created_at=get_laravel_datetime(),
        updated_at=get_laravel_datetime()
    )
    db.add(invite)
    if not commit:
        db.flush()
    else:
        db.commit()
        db.refresh(invite)
    return invite


def update_invite(db: Session, id: int = 0, values: Dict = None, commit: bool = False):
    update_values = dict(values) if values else {}
    update_values['updated_at'] = get_laravel_datetime()
    db.query(Invite).filter_by(id=id).update(update_values)
    if not commit:
        db.flush()
    else:
        db.commit()
    return True


def delete_invite(db: Session, id: int = 0, commit: bool = False):
    values = {
        'updated_at': get_laravel_datetime(),
        'deleted_at': get_laravel_datetime(),
    }
    db.query(Invite).filter_by(id=id).update(values)
    if not commit:
        db.flush()
    else:
        db.commit()
    return True


def force_delete_invite(db: Session, id: int = 0, commit: bool = False):
    db.query(Invite).filter_by(id=id).delete()
    if not commit:
        db.flush()
    else:
        db.commit()
    return True


def get_single_invite_by_id(db: Session, id: int = 0):
    return db.query(Invite).options(selectinload(Invite.team), selectinload(Invite.role)).filter_by(id=id, deleted_at=None).first()

def get_just_single_invite_by_id(db: Session, id: int = 0):
    return db.query(Invite).filter_by(id=id, deleted_at=None).first()


def get_invite_by_token(db: Session, token: str):
    return (
        db.query(Invite)
        .options(selectinload(Invite.team), selectinload(Invite.role))
        .filter_by(token=token, deleted_at=None)
        .first()
    )

def get_invites(db: Session, filters: Dict = None):
    filters = filters or {}
    query = db.query(Invite).options(selectinload(Invite.team), selectinload(Invite.role)).filter(Invite.deleted_at == None)
    
    if 'user_id' in filters:
        query = query.filter_by(user_id=filters['user_id'])
        
    if 'team_id' in filters:
        query = query.filter_by(team_id=filters['team_id'])
        
    if 'email' in filters:
        query = query.filter(func.lower(Invite.email) == str(filters['email']).strip().lower())
        
    if 'status' in filters:
        query = query.filter_by(status=filters['status'])
        
    if 'sent_by' in filters:
        query = query.filter_by(sent_by=filters['sent_by'])
        
    return query.order_by(desc(Invite.created_at))


# --- Utility ---
def get_invite_by_email_and_team(db: Session, email: str, team_id: int, role_id: int = None):
    """
    Check if a pending invite already exists for this email on this team (and optional role).
    """
    conditions = [
        func.lower(Invite.email) == str(email).strip().lower(),
        Invite.team_id == team_id,
        Invite.status == 0,
        Invite.deleted_at.is_(None),
    ]
    if role_id is not None:
        conditions.append(Invite.role_id == role_id)
    return db.query(db.query(Invite.id).filter(*conditions).exists()).scalar()