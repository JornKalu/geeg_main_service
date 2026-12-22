from typing import Dict
from sqlalchemy import Column, String, BigInteger, SmallInteger, Text, Date, DateTime, CheckConstraint, desc
from sqlalchemy.orm import Session
from sqlalchemy.sql import func
from sqlalchemy.sql.schema import ForeignKey
from database.db import Base, get_laravel_datetime


class Profile(Base):
    __tablename__ = "profiles"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id"), nullable=False)
    country_id = Column(BigInteger, ForeignKey("countries.id"), nullable=True)
    industry_id = Column(BigInteger, ForeignKey("industries.id"), nullable=True)
    category_id = Column(BigInteger, ForeignKey("categories.id"), nullable=True)
    first_name = Column(String(100), nullable=True)
    other_name = Column(String(100), nullable=True)
    last_name = Column(String(100), nullable=True)
    gender = Column(String(20), nullable=True)
    date_of_birth = Column(Date, nullable=True)
    location = Column(String(255), nullable=True)
    nin = Column(String(255), nullable=True)
    bvn = Column(String(255), nullable=True)
    tin = Column(String(100), nullable=True)
    bio = Column(Text, nullable=True)
    avatar = Column(String(500), nullable=True)
    banner = Column(String(500), nullable=True)
    status = Column(SmallInteger, default=1) # 1=active, 0=inactive
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True), nullable=True)


def create_profile(db: Session, user_id: int, country_id: int = None, industry_id: int = None, category_id: int = None, first_name: str = None, last_name: str = None, commit: bool = False):
    profile = Profile(
        user_id=user_id,
        country_id=country_id,
        industry_id=industry_id,
        category_id=category_id,
        first_name=first_name,
        last_name=last_name,
        created_at=get_laravel_datetime(),
        updated_at=get_laravel_datetime()
    )
    db.add(profile)
    if commit == False:
        db.flush()
    else:
        db.commit()
        db.refresh(profile)
    return profile


def update_profile(db: Session, id: int = 0, values: Dict = {}, commit: bool = False):
    values['updated_at'] = get_laravel_datetime()
    db.query(Profile).filter_by(id=id).update(values)
    if commit == False:
        db.flush()
    else:
        db.commit()
    return True

def update_profile_by_user_id(db: Session, user_id: int = 0, values: Dict = None, commit: bool = False):
    update_values = dict(values) if values else {}
    update_values['updated_at'] = get_laravel_datetime()
    db.query(Profile).filter_by(user_id=user_id).update(update_values)
    if commit == False:
        db.flush()
    else:
        db.commit()
    return True

def delete_profile(db: Session, id: int = 0, commit: bool = False):
    values = {
        'updated_at': get_laravel_datetime(),
        'deleted_at': get_laravel_datetime(),
    }
    db.query(Profile).filter_by(id=id).update(values)
    if commit == False:
        db.flush()
    else:
        db.commit()
    return True


def force_delete_profile(db: Session, id: int = 0, commit: bool = False):
    db.query(Profile).filter_by(id=id).delete()
    if commit == False:
        db.flush()
    else:
        db.commit()
    return True


def get_single_profile_by_id(db: Session, id: int = 0):
    return db.query(Profile).filter_by(id=id).first()


def get_single_profile_by_user_id(db: Session, user_id: int):
    """
    Retrieves the profile for a specific user.
    """
    return db.query(Profile).filter_by(user_id=user_id, deleted_at=None).first()


def get_profiles(db: Session, filters: Dict = {}):
    query = db.query(Profile).filter(Profile.deleted_at == None)
    
    if 'country_id' in filters:
        query = query.filter_by(country_id=filters['country_id'])
    
    if 'industry_id' in filters:
        query = query.filter_by(industry_id=filters['industry_id'])
        
    if 'category_id' in filters:
        query = query.filter_by(category_id=filters['category_id'])
        
    if 'gender' in filters:
        query = query.filter_by(gender=filters['gender'])

    if 'name' in filters:
        search = f"%{filters['name']}%"
        query = query.filter(
            (Profile.first_name.ilike(search)) | 
            (Profile.last_name.ilike(search))
        )
        
    return query.order_by(desc(Profile.created_at))