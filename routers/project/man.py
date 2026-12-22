from typing import List, Dict
from fastapi import APIRouter, Request, Depends, HTTPException, Query, BackgroundTasks, status
from modules.authentication.auth import auth
from modules.projects.manage import add_teams_to_project, remove_teams_from_project, insert_new_project, update_existing_project, delete_existing_project, retrieve_projects, retrieve_single_project, insert_new_milestone, update_existing_milestone, delete_existing_milestone, retrieve_milestones, retrieve_single_milestone
from modules.projects.lifecycle import (
    poke_project_role,
    list_project_pokes,
    respond_to_poke,
    complete_project,
    reuse_project,
    create_guest_claim,
    list_guest_claims_for_project,
)
from database.schema import ProjectTeamsModel, ErrorResponse, PlainResponse, MilestoneModel, ProjectModel, CreateProjectModel, UpdateProjectModel, ProjectResponseModel, CreateMilestoneModel, UpdateMilestoneModel, MilestoneResponseModel
from schemas.proj import (
    CreatePokeModel,
    RespondPokeModel,
    PokeModel,
    PokeResponseModel,
    ReuseProjectModel,
    CreateGuestClaimModel,
    GuestClaimModel,
    GuestClaimResponseModel,
)
from database.db import get_db
from sqlalchemy.orm import Session
from fastapi_pagination import LimitOffsetPage, Page

router = APIRouter(
    prefix="/projects",
    tags=["projects"]
)


@router.post("/create", response_model=ProjectResponseModel, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def create(request: Request, fields: CreateProjectModel, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    req = insert_new_project(db=db, currency_id=fields.currency_id, name=fields.name, start_date=fields.start_date, end_date=fields.end_date, created_by=user['id'], total_fee=fields.total_fee, description=fields.description, visibility=fields.visibility, tag=fields.tag, team_ids=fields.team_ids)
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


@router.post("/{project_id}/complete")
def project_complete(project_id: int, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    result = complete_project(db=db, project_id=project_id, user_id=user['id'])
    if not result.get('status'):
        code = status.HTTP_403_FORBIDDEN if "Only project creator" in (result.get('message') or "") else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=result.get('message'))
    return result


@router.post("/{project_id}/reuse", response_model=ProjectResponseModel)
def project_reuse(project_id: int, fields: ReuseProjectModel, background_tasks: BackgroundTasks, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    result = reuse_project(db=db, source_project_id=project_id, user_id=user['id'], payload=fields.model_dump(exclude_unset=True), background_tasks=background_tasks)
    if not result.get('status'):
        code = status.HTTP_403_FORBIDDEN if "Only project creator" in (result.get('message') or "") else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=result.get('message'))
    return result


@router.post("/{project_id}/poke", response_model=PokeResponseModel)
def project_poke(project_id: int, fields: CreatePokeModel, background_tasks: BackgroundTasks, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    result = poke_project_role(db=db, project_id=project_id, role_id=fields.role_id, user_id=user['id'], message=fields.message, background_tasks=background_tasks)
    if not result.get('status'):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result.get('message'))
    return result


@router.get("/{project_id}/pokes", response_model=Page[PokeModel])
def project_pokes_list(project_id: int, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db), poke_status: int = Query(None, alias="status")):
    data, err = list_project_pokes(db=db, project_id=project_id, user_id=user['id'], status=poke_status)
    if err:
        code = status.HTTP_403_FORBIDDEN if "Only project creator" in err else status.HTTP_404_NOT_FOUND
        raise HTTPException(status_code=code, detail=err)
    return data


@router.post("/pokes/{poke_id}/respond", response_model=PokeResponseModel)
def project_poke_respond(poke_id: int, fields: RespondPokeModel, background_tasks: BackgroundTasks, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    result = respond_to_poke(db=db, poke_id=poke_id, owner_user_id=user['id'], action=fields.action, background_tasks=background_tasks)
    if not result.get('status'):
        code = status.HTTP_403_FORBIDDEN if "Unauthorized" in (result.get('message') or "") else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=result.get('message'))
    return result


@router.post("/{project_id}/guest-claims", response_model=GuestClaimResponseModel)
def project_guest_claim_create(project_id: int, fields: CreateGuestClaimModel, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    result = create_guest_claim(
        db=db,
        project_id=project_id,
        team_id=fields.team_id,
        role_id=fields.role_id,
        user_id=user['id'],
        guest_name=fields.guest_name,
        guest_email=fields.guest_email,
        guest_phone=fields.guest_phone,
    )
    if not result.get('status'):
        code = status.HTTP_403_FORBIDDEN if "Only project creator" in (result.get('message') or "") else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=result.get('message'))
    return result


@router.get("/{project_id}/guest-claims", response_model=Page[GuestClaimModel])
def project_guest_claims_list(project_id: int, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    data, err = list_guest_claims_for_project(db=db, project_id=project_id, user_id=user['id'])
    if err:
        code = status.HTTP_403_FORBIDDEN if "Only project creator" in err else status.HTTP_404_NOT_FOUND
        raise HTTPException(status_code=code, detail=err)
    return data
