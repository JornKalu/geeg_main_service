from typing import Dict, List
from sqlalchemy import Column, BigInteger, SmallInteger, DateTime, ForeignKey, UniqueConstraint, desc, select
from sqlalchemy.orm import Session, relationship
from sqlalchemy.sql import func
from database.db import Base, get_laravel_datetime


class ProjectTeam(Base):
    __tablename__ = "projects_teams"

    # Auto-incrementing BigInteger primary key mirroring BIGINT UNSIGNED AUTO_INCREMENT
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    
    # Foreign Keys with cascading deletes
    project_id = Column(BigInteger, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    team_id = Column(BigInteger, ForeignKey("teams.id", ondelete="CASCADE"), nullable=False)
    created_by = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    
    status = Column(SmallInteger, nullable=False, default=1)  # 1: active, 0: inactive
    
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    # Unique constraint mirroring UNIQUE KEY uk_project_teams (project_id, team_id)
    __table_args__ = (
        UniqueConstraint("project_id", "team_id", name="uk_project_teams"),
    )

    # Model Relationships
    # project = relationship("Project", backref="project_teams")
    # team = relationship("Team", backref="project_teams")
    # creator = relationship("User", backref="created_project_teams")


def create_project_team(db: Session, project_id: int, team_id: int, created_by: int, values: Dict = {}, commit: bool = False):
    now = get_laravel_datetime()
    project_team = ProjectTeam(
        project_id=project_id,
        team_id=team_id,
        created_by=created_by,
        **values,
        created_at=now,
        updated_at=now
    )
    db.add(project_team)
    if not commit:
        db.flush()
    else:
        db.commit()
        db.refresh(project_team)
    return project_team


def update_project_team(db: Session, project_team_id: int, values: Dict = {}, commit: bool = False):
    values['updated_at'] = get_laravel_datetime()
    db.query(ProjectTeam).filter_by(id=project_team_id).update(values)
    if not commit:
        db.flush()
    else:
        db.commit()
    return True


def delete_project_team(db: Session, project_team_id: int, commit: bool = False):
    values = {
        'status': 0,
        'updated_at': get_laravel_datetime(),
        'deleted_at': get_laravel_datetime(),
    }
    db.query(ProjectTeam).filter_by(id=project_team_id).update(values)
    if not commit:
        db.flush()
    else:
        db.commit()
    return True


def force_delete_project_team(db: Session, project_team_id: int, commit: bool = False):
    db.query(ProjectTeam).filter_by(id=project_team_id).delete()
    if not commit:
        db.flush()
    else:
        db.commit()
    return True


def get_single_project_team_by_id(db: Session, project_team_id: int):
    return db.query(ProjectTeam).filter_by(id=project_team_id).first()


def get_teams_by_project(db: Session, project_id: int) -> List[ProjectTeam]:
    """
    Fetches all active team associations for a given project.
    """
    return db.query(ProjectTeam).filter_by(
        project_id=project_id,
        status=1,
        deleted_at=None
    ).order_by(desc(ProjectTeam.created_at)).all()


def get_projects_teams(db: Session, filters: Dict = {}):
    query = db.query(ProjectTeam).filter(ProjectTeam.deleted_at == None)
    
    if 'project_id' in filters:
        query = query.filter_by(project_id=filters['project_id'])
        
    if 'team_id' in filters:
        query = query.filter_by(team_id=filters['team_id'])
        
    if 'created_by' in filters:
        query = query.filter_by(created_by=filters['created_by'])
        
    if 'status' in filters:
        query = query.filter_by(status=filters['status'])
        
    return query.order_by(desc(ProjectTeam.created_at))

def count_projects_teams(db: Session, filters: Dict = {}):
    query = db.query(ProjectTeam).filter(ProjectTeam.deleted_at == None)
    
    if 'project_id' in filters:
        query = query.filter_by(project_id=filters['project_id'])
        
    if 'team_id' in filters:
        query = query.filter_by(team_id=filters['team_id'])
        
    if 'created_by' in filters:
        query = query.filter_by(created_by=filters['created_by'])
        
    if 'status' in filters:
        query = query.filter_by(status=filters['status'])

    return query.count()


def get_project_ids_from_teams_using_team_ids(db: Session, team_ids: list[int]):
    stmt = (
        select(ProjectTeam.project_id.distinct())
        .where(
            ProjectTeam.team_id.in_(team_ids),
            ProjectTeam.deleted_at.is_(None),   # optional soft delete check
            ProjectTeam.status == 1             # optional active check
        )
    )
    return db.execute(stmt).scalars().all()

def get_project_teams_by_project_id_team_ids(db: Session, project_id: int, team_ids: list[int]):
    return db.query(ProjectTeam).filter(
		ProjectTeam.project_id == project_id,
		ProjectTeam.team_id.in_(team_ids),
		ProjectTeam.deleted_at.is_(None),
	).all()

def get_only_single_project_team(db: Session, project_id: int, team_id: int):
    return db.query(ProjectTeam).filter_by(project_id=project_id, team_id=team_id).first()
