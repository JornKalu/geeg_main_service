from typing import Dict, List
from sqlalchemy import Column, String, BigInteger, SmallInteger, Text, DateTime, ForeignKey, desc
from sqlalchemy.orm import Session, relationship, selectinload
from sqlalchemy.sql import func
from database.db import Base, get_laravel_datetime


class Team(Base):
    __tablename__ = "teams"

    # Auto-incrementing BigInteger primary key mirroring BIGINT UNSIGNED AUTO_INCREMENT
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    
    name = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    status = Column(SmallInteger, nullable=False, default=1)  # 1: active, 0: inactive
    
    # Foreign Key with ON DELETE CASCADE
    created_by = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    roles = relationship("Role", back_populates="team", lazy="selectin",
                         primaryjoin="and_(Team.id == Role.team_id, Role.deleted_at.is_(None))")
    invites = relationship("Invite", back_populates="team", lazy="select")

    # Relationship to User model
    creator = relationship("User", backref="teams")


def create_team(db: Session, name: str, created_by: int, values: Dict = None, commit: bool = False):
    now = get_laravel_datetime()
    extra_values = dict(values) if values else {}
    team = Team(
        name=name,
        created_by=created_by,
        **extra_values,
        created_at=now,
        updated_at=now
    )
    db.add(team)
    if not commit:
        db.flush()
    else:
        db.commit()
        db.refresh(team)
    return team


def update_team(db: Session, team_id: int, values: Dict = None, commit: bool = False):
    update_values = dict(values) if values else {}
    update_values['updated_at'] = get_laravel_datetime()
    db.query(Team).filter_by(id=team_id).update(update_values)
    if not commit:
        db.flush()
    else:
        db.commit()
    return True


def delete_team(db: Session, team_id: int, commit: bool = False):
    values = {
        'status': 0,
        'updated_at': get_laravel_datetime(),
        'deleted_at': get_laravel_datetime(),
    }
    db.query(Team).filter_by(id=team_id).update(values)
    if not commit:
        db.flush()
    else:
        db.commit()
    return True


def force_delete_team(db: Session, team_id: int, commit: bool = False):
    db.query(Team).filter_by(id=team_id).delete()
    if not commit:
        db.flush()
    else:
        db.commit()
    return True


def get_single_team_by_id(db: Session, team_id: int):
    from .roles import Role
    from .roles_users import Role_User
    from .users import User
    return (
        db.query(Team)
        .options(
            selectinload(Team.roles)
            .selectinload(Role.role_users)
            .selectinload(Role_User.user)
            .selectinload(User.profile)
        )
        .filter_by(id=team_id, deleted_at=None)
        .first()
    )

def get_just_single_team_by_id(db: Session, team_id: int):
    return db.query(Team).filter_by(id=team_id).first()


def get_teams_by_creator(db: Session, creator_id: int) -> List[Team]:
    """
    Fetches all active teams created by a specific user.
    """
    return db.query(Team).filter_by(
        created_by=creator_id,
        status=1,
        deleted_at=None
    ).order_by(desc(Team.created_at)).all()


def get_teams(db: Session, filters: Dict = None):
    from .roles import Role
    from .roles_users import Role_User
    from .users import User
    filters = filters or {}
    query = (
        db.query(Team)
        .options(
            selectinload(Team.roles)
            .selectinload(Role.role_users)
            .selectinload(Role_User.user)
            .selectinload(User.profile)
        )
        .filter(Team.deleted_at == None)
    )
    
    if 'status' in filters:
        query = query.filter_by(status=filters['status'])
        
    if 'created_by' in filters:
        query = query.filter_by(created_by=filters['created_by'])
        
    if 'name' in filters:
        query = query.filter(Team.name.ilike(f"%{filters['name']}%"))
        
    return query.order_by(desc(Team.created_at))