from typing import Dict
from sqlalchemy import Column, BigInteger, SmallInteger, Text, DateTime, ForeignKey, desc
from sqlalchemy.orm import Session, relationship, selectinload
from sqlalchemy.sql import func
from database.db import Base, get_laravel_datetime


class ProjectPoke(Base):
    __tablename__ = "project_pokes"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    project_id = Column(BigInteger, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    role_id = Column(BigInteger, ForeignKey("roles.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    message = Column(Text, nullable=True)
    status = Column(SmallInteger, default=0)  # 0=pending, 1=approved, 2=declined
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    user = relationship("User", primaryjoin="User.id == ProjectPoke.user_id", foreign_keys=[user_id], lazy="selectin")
    role = relationship("Role", primaryjoin="Role.id == ProjectPoke.role_id", foreign_keys=[role_id], lazy="selectin")
    project = relationship("Project", primaryjoin="Project.id == ProjectPoke.project_id", foreign_keys=[project_id], lazy="select")


def create_project_poke(db: Session, project_id: int, role_id: int, user_id: int, message: str = None, status: int = 0, commit: bool = False):
    now = get_laravel_datetime()
    poke = ProjectPoke(
        project_id=project_id,
        role_id=role_id,
        user_id=user_id,
        message=message,
        status=status,
        created_at=now,
        updated_at=now,
    )
    db.add(poke)
    if not commit:
        db.flush()
    else:
        db.commit()
        db.refresh(poke)
    return poke


def update_project_poke(db: Session, id: int, values: Dict = None, commit: bool = False):
    update_values = dict(values) if values else {}
    update_values["updated_at"] = get_laravel_datetime()
    db.query(ProjectPoke).filter_by(id=id).update(update_values)
    if not commit:
        db.flush()
    else:
        db.commit()
    return True


def get_single_project_poke_by_id(db: Session, id: int):
    from .users import User
    return (
        db.query(ProjectPoke)
        .options(selectinload(ProjectPoke.user).selectinload(User.profile), selectinload(ProjectPoke.role))
        .filter_by(id=id, deleted_at=None)
        .first()
    )


def has_pending_poke(db: Session, project_id: int, role_id: int, user_id: int) -> bool:
    return db.query(
        db.query(ProjectPoke.id)
        .filter(
            ProjectPoke.project_id == project_id,
            ProjectPoke.role_id == role_id,
            ProjectPoke.user_id == user_id,
            ProjectPoke.status == 0,
            ProjectPoke.deleted_at.is_(None),
        )
        .exists()
    ).scalar()


def get_project_pokes(db: Session, project_id: int, filters: Dict = None):
    from .users import User
    filters = filters or {}
    query = (
        db.query(ProjectPoke)
        .options(selectinload(ProjectPoke.user).selectinload(User.profile), selectinload(ProjectPoke.role))
        .filter(ProjectPoke.project_id == project_id, ProjectPoke.deleted_at.is_(None))
    )
    if "status" in filters:
        query = query.filter_by(status=filters["status"])
    if "role_id" in filters:
        query = query.filter_by(role_id=filters["role_id"])
    return query.order_by(desc(ProjectPoke.created_at))
