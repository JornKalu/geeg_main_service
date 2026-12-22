from modules.projects.manage import insert_new_role, insert_multiple_new_role, update_existing_role, delete_existing_role, retrieve_roles, retrieve_single_role, add_user_to_role, send_invite, accept_invite, reject_invite, delete_existing_invite, retrieve_invites, retrieve_single_invite
from modules.projects.lifecycle import accept_invite_by_token
from database.schema import RoleModel, CreateRoleModel, UpdateRoleModel, RoleResponseModel, AddUserToRoleModel, InviteModel, InviteResponseModel, SendInviteModel, AcceptInviteModel, RejectInviteModel, CreateMultipleRoleModel, MultipleRoleResponseModel
from schemas.proj import AcceptInviteByTokenModel
from typing import Optional
from fastapi import APIRouter, Request, Depends, Query, BackgroundTasks
from fastapi_pagination import Page
from sqlalchemy.orm import Session
from database.db import get_db
from database.schema import (
    ErrorResponse, PlainResponse, TeamModel, CreateTeamModel,
    UpdateTeamModel, TeamResponseModel,
)
from modules.authentication.auth import auth
from modules.projects.manage import (
    insert_new_team, update_existing_team, delete_existing_team,
    retrieve_teams, retrieve_single_team,
)

router = APIRouter(
    prefix="/teams",
    tags=["teams"],
    responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
)


@router.post("/create", response_model=TeamResponseModel)
def create(request: Request, fields: CreateTeamModel, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    return insert_new_team(db=db, name=fields.name, created_by=user['id'], description=fields.description, roles=[role.model_dump() for role in fields.roles])


@router.post("/update/{team_id}", response_model=PlainResponse)
def update(request: Request, fields: UpdateTeamModel, team_id: int, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    return update_existing_team(db=db, id=team_id, user_id=user['id'], values=fields.model_dump(exclude_unset=True))


@router.get("/delete/{team_id}", response_model=PlainResponse)
def delete(request: Request, team_id: int, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    return delete_existing_team(db=db, id=team_id, user_id=user['id'])


@router.get("/", response_model=Page[TeamModel])
def get_all(request: Request, db: Session = Depends(get_db), user=Depends(auth.auth_wrapper), name: Optional[str] = Query(None), created_by: Optional[int] = Query(None), status: Optional[int] = Query(None, ge=0, le=1)):
    filters = {}
    if name is not None:
        filters['name'] = name
    if created_by is not None:
        filters['created_by'] = created_by
    if status is not None:
        filters['status'] = status
    return retrieve_teams(db=db, filters=filters)


@router.get("/get_single/{team_id}", response_model=TeamResponseModel)
def get_single(request: Request, team_id: int, db: Session = Depends(get_db), user=Depends(auth.auth_wrapper)):
    return retrieve_single_team(db=db, id=team_id)



@router.post("/roles/create", response_model=RoleResponseModel, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def roles_create(request: Request, fields: CreateRoleModel, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    req = insert_new_role(db=db, user_id=user['id'], team_id=fields.team_id, name=fields.name, fee=fields.fee, description=fields.description, icon=fields.icon)
    return req

@router.post("/roles/create_multiple", response_model=MultipleRoleResponseModel, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def roles_create_multiple(request: Request, fields: CreateMultipleRoleModel, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    roles = []
    if fields.roles != []:
        roles = [t.model_dump() for t in fields.roles]
    req = insert_multiple_new_role(db=db, user_id=user['id'], team_id=fields.team_id, roles=roles)
    return req

@router.post("/roles/update/{role_id}", response_model=PlainResponse, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def roles_update(request: Request, fields: UpdateRoleModel, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db), role_id: int=0):
    values = fields.model_dump(exclude_unset=True)
    req = update_existing_role(db=db, user_id=user['id'], id=role_id, values=values)
    return req

@router.get("/roles/delete/{role_id}", response_model=PlainResponse, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def roles_delete(request: Request, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db), role_id: int = 0):
    return delete_existing_role(db=db, id=role_id, user_id=user['id'])

@router.get("/roles", response_model=Page[RoleModel], responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def roles_get_all(request: Request, db: Session = Depends(get_db), user=Depends(auth.auth_wrapper), name: str = Query(None), team_id: int = Query(None), status: int = Query(None)):
    filters = {}
    if name:
        filters['name'] = name
    if team_id is not None:
        filters['team_id'] = team_id
    if status is not None:
        filters['status'] = status
    return retrieve_roles(db=db, filters=filters)

@router.get("/roles/get_single/{role_id}", response_model=RoleResponseModel, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def roles_get_single(request: Request, db: Session = Depends(get_db), user=Depends(auth.auth_wrapper), role_id: int = 0):
    return retrieve_single_role(db=db, id=role_id)

@router.post("/invites/send", response_model=InviteResponseModel, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def invites_send(request: Request, fields: SendInviteModel, background_tasks: BackgroundTasks, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    req = send_invite(db=db, user_id=user['id'], team_id=fields.team_id, role_id=fields.role_id, email=fields.email, full_name=fields.full_name, message=fields.message, background_tasks=background_tasks)
    return req

@router.post("/invites/accept", response_model=PlainResponse, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def invites_accept(request: Request, fields: AcceptInviteModel, background_tasks: BackgroundTasks, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    req = accept_invite(db=db, user_id=user['id'], invite_id=fields.invite_id, background_tasks=background_tasks)
    return req

@router.post("/invites/accept-by-token", response_model=PlainResponse, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def invites_accept_by_token(request: Request, fields: AcceptInviteByTokenModel, background_tasks: BackgroundTasks, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    return accept_invite_by_token(db=db, token=fields.token, user_id=user['id'], background_tasks=background_tasks)

@router.post("/invites/reject", response_model=PlainResponse, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def invites_reject(request: Request, fields: RejectInviteModel, background_tasks: BackgroundTasks, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    req = reject_invite(db=db, user_id=user['id'], invite_id=fields.invite_id, background_tasks=background_tasks)
    return req

@router.get("/invites/delete/{invite_id}", response_model=PlainResponse, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def invites_delete(request: Request, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db), invite_id: int = 0):
    return delete_existing_invite(db=db, id=invite_id, user_id=user['id'])

@router.get("/invites", response_model=Page[InviteModel], responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def invites_get_all(request: Request, db: Session = Depends(get_db), user=Depends(auth.auth_wrapper), team_id: int = Query(None), sent_by: int = Query(None), status: int = Query(None)):
    filters = {}
    if team_id is not None:
        filters['team_id'] = team_id
    if sent_by is not None:
        # Prevent reading invites sent by other users
        filters['sent_by'] = user['id']
    else:
        filters['email'] = user['email']
    if status is not None:
        filters['status'] = status
    return retrieve_invites(db=db, filters=filters)

@router.get("/invites/get_single/{invite_id}", response_model=InviteResponseModel, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def invites_get_single(request: Request, db: Session = Depends(get_db), user=Depends(auth.auth_wrapper), invite_id: int = 0):
    return retrieve_single_invite(db=db, id=invite_id, user_id=user['id'], user_email=user['email'])


