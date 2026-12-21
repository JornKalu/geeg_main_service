from typing import List, Dict
from fastapi import APIRouter, Request, Depends, HTTPException, Query
from modules.authentication.auth import auth
from modules.projects.manage import add_teams_to_project, remove_teams_from_project, insert_new_project, update_existing_project, delete_existing_project, retrieve_projects, retrieve_single_project, insert_new_milestone, update_existing_milestone, delete_existing_milestone, retrieve_milestones, retrieve_single_milestone
from database.schema import ProjectTeamsModel, ErrorResponse, PlainResponse, MilestoneModel, ProjectModel, CreateProjectModel, UpdateProjectModel, ProjectResponseModel, CreateMilestoneModel, UpdateMilestoneModel, MilestoneResponseModel
from database.db import get_db
from sqlalchemy.orm import Session
from fastapi_pagination import LimitOffsetPage, Page

router = APIRouter(
    prefix="/projects",
    tags=["projects"]
)


@router.post("/create", response_model=ProjectResponseModel, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def create(request: Request, fields: CreateProjectModel, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    req = insert_new_project(db=db, currency_id=fields.currency_id, name=fields.name, start_date=fields.start_date, end_date=fields.end_date, created_by=user['id'], total_fee=fields.total_fee, description=fields.description, visibility=fields.visibility, team_ids=fields.team_ids)
    return req

@router.post("/update/{project_id}", response_model=PlainResponse, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def update(request: Request, fields: UpdateProjectModel, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db), project_id: int=0):
    values = fields.model_dump()
    req = update_existing_project(db=db, id=project_id, values=values, user_id=user['id'])
    return req

@router.get("/delete/{project_id}", response_model=PlainResponse, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def delete(request: Request, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db), project_id: int = 0):
    return delete_existing_project(db=db, id=project_id, user_id=user['id'])

@router.get("/", response_model=Page[ProjectModel], responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def get_all(request: Request, db: Session = Depends(get_db), user=Depends(auth.auth_wrapper), name: str = Query(None), currency_id: int = Query(None), user_id: int = Query(None), status: int = Query(None), visibility: int = Query(None), active: int = Query(None)):
    filters = {}
    if user_id is None:
        user_id = user['id'] if active == 1 else 0
    if name:
        filters['name'] = name
    if currency_id is not None:
        filters['currency_id'] = currency_id
    if status is not None:
        filters['status'] = status
    if visibility is not None:
        filters['visibility'] = visibility
    return retrieve_projects(db=db, filters=filters, user_id=user_id, active=active, current_user_id=user['id'])

@router.get("/get_single/{project_id}", response_model=ProjectResponseModel, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def get_single(request: Request, db: Session = Depends(get_db), user=Depends(auth.auth_wrapper), project_id: int = 0):
    return retrieve_single_project(db=db, id=project_id, current_user_id=user['id'])

@router.post("/milestones/create", response_model=MilestoneResponseModel, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def milestones_create(request: Request, fields: CreateMilestoneModel, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    req = insert_new_milestone(db=db, created_by=user['id'], project_id=fields.project_id, name=fields.name, rank=fields.rank, description=fields.description, start_date=fields.start_date, end_date=fields.end_date, assigned_to=fields.assigned_to)
    return req

@router.post("/milestones/update/{milestone_id}", response_model=PlainResponse, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def milestones_update(request: Request, fields: UpdateMilestoneModel, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db), milestone_id: int=0):
    values = fields.model_dump()
    req = update_existing_milestone(db=db, id=milestone_id, values=values, user_id=user['id'])
    return req

@router.get("/milestones/delete/{milestone_id}", response_model=PlainResponse, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def milestones_delete(request: Request, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db), milestone_id: int = 0):
    return delete_existing_milestone(db=db, id=milestone_id, user_id=user['id'])

@router.get("/milestones", response_model=Page[MilestoneModel], responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def milestones_get_all(request: Request, db: Session = Depends(get_db), user=Depends(auth.auth_wrapper), name: str = Query(None), project_id: int = Query(None), status: int = Query(None)):
    filters = {}
    if name:
        filters['name'] = name
    if project_id is not None:
        filters['project_id'] = project_id
    if status is not None:
        filters['status'] = status
    return retrieve_milestones(db=db, filters=filters)

@router.get("/milestones/get_single/{milestone_id}", response_model=MilestoneResponseModel, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def milestones_get_single(request: Request, db: Session = Depends(get_db), user=Depends(auth.auth_wrapper), milestone_id: int = 0):
    return retrieve_single_milestone(db=db, id=milestone_id)


@router.post("/teams/add/{project_id}", response_model=PlainResponse)
def teams_add(request: Request, project_id: int, fields: ProjectTeamsModel, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    return add_teams_to_project(db=db, project_id=project_id, team_ids=fields.team_ids, user_id=user['id'])


@router.post("/teams/remove/{project_id}", response_model=PlainResponse)
def teams_remove(request: Request, project_id: int, fields: ProjectTeamsModel, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    return remove_teams_from_project(db=db, project_id=project_id, team_ids=fields.team_ids, user_id=user['id'])
