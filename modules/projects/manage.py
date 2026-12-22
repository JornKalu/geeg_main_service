from typing import Dict, List, Any
import logging
from sqlalchemy.orm import Session
from database.model import create_project, update_project, delete_project, get_single_project_by_id, get_just_single_project_by_id, get_projects, create_wallet, create_role, update_role, delete_role, get_single_role_by_id, get_just_single_role_by_id, get_roles, create_role_user, check_user_has_role, create_milestone, update_milestone, delete_milestone, get_single_milestone_by_id, get_milestones, create_invite, update_invite, delete_invite, get_single_invite_by_id, get_invites, get_invite_by_email_and_team, get_single_user_by_email, get_just_single_user_by_id, get_just_single_invite_by_id, get_role_ids_from_roles_users_by_user_id, get_teams_ids_from_roles_using_role_ids, get_roles_fee_sum, get_project_ids_from_teams_using_team_ids, create_team, update_team, delete_team, get_single_team_by_id, get_just_single_team_by_id, get_teams_by_creator, get_teams, create_project_team, count_projects_teams, get_project_teams_by_project_id_team_ids, update_project_team, delete_project_team, get_only_single_project_team
from models.roles_users import get_only_single_role_user, update_role_user
from modules.utils.tools import process_schema_dictionary, process_date_string
from modules.messaging.email import e_notification
from fastapi_pagination.ext.sqlalchemy import paginate

logger = logging.getLogger(__name__)


def _dispatch_email(background_tasks, **kwargs):
	if background_tasks is not None:
		background_tasks.add_task(e_notification, **kwargs)
	else:
		try:
			e_notification(**kwargs)
		except Exception:
			logger.exception("Failed to send notification email")


def _get_user_member_project_ids(db: Session, user_id: int) -> List[int]:
	role_ids = get_role_ids_from_roles_users_by_user_id(db=db, user_id=user_id)
	if not role_ids:
		return []
	team_ids = get_teams_ids_from_roles_using_role_ids(db=db, role_ids=role_ids)
	if not team_ids:
		return []
	return list(get_project_ids_from_teams_using_team_ids(db=db, team_ids=team_ids))


def _assign_or_restore_role_user(db: Session, user_id: int, role_id: int, invite_id: int = None):
	existing = get_only_single_role_user(db=db, user_id=user_id, role_id=role_id)
	if existing is None:
		create_role_user(db=db, user_id=user_id, role_id=role_id, invite_id=invite_id, status=1)
	elif existing.deleted_at is not None or existing.status != 1:
		update_role_user(db=db, id=existing.id, values={'deleted_at': None, 'status': 1, 'invite_id': invite_id})

def insert_new_project(db: Session, currency_id: int, name: str, start_date: str, end_date: str, created_by: int, total_fee: float = 0.0, description: str = None, visibility: int = 0, tag: str = None, team_ids: List[int] = None):
	team_ids = list(dict.fromkeys(team_ids or []))
	error = _validate_project_teams(db=db, team_ids=team_ids, user_id=created_by)
	if error:
		return error
	start_date = process_date_string(date_str=start_date)
	end_date = process_date_string(date_str=end_date)
	project = create_project(db=db, currency_id=currency_id, name=name, start_date=start_date, end_date=end_date, created_by=created_by, total_fee=total_fee, description=description, visibility=visibility, tag=tag, status=1)
	create_wallet(db=db, currency_id=currency_id, project_id=project.id, status=1)
	_attach_project_teams(db=db, project_id=project.id, team_ids=team_ids, user_id=created_by)
	db.expire(project, ['teams'])
	return {
		'status': True,
		'message': 'Success',
		'data': project
	}


def _validate_project_teams(db: Session, team_ids: List[int], user_id: int):
	# Validate the whole batch before writing anything.
	for team_id in team_ids:
		team = get_just_single_team_by_id(db=db, team_id=team_id)
		if team is None or team.deleted_at is not None or team.status != 1:
			return {'status': False, 'message': f'Active team {team_id} not found', 'data': None}
		if team.created_by != user_id:
			return {'status': False, 'message': f'Only team creator can attach team {team_id}', 'data': None}
	return None


def _attach_project_teams(db: Session, project_id: int, team_ids: List[int], user_id: int):
	for team_id in team_ids:
		# Include soft-deleted rows because the project/team pair is unique.
		link = get_only_single_project_team(db=db, project_id=project_id, team_id=team_id)
		if link is None:
			create_project_team(db=db, project_id=project_id, team_id=team_id, created_by=user_id)
		elif link.deleted_at is not None or link.status != 1:
			update_project_team(db=db, project_team_id=link.id, values={'status': 1, 'deleted_at': None})


def add_teams_to_project(db: Session, project_id: int, team_ids: List[int], user_id: int):
	project = get_just_single_project_by_id(db=db, id=project_id)
	if project is None:
		return {'status': False, 'message': 'Project not found'}
	if project.created_by != user_id:
		return {'status': False, 'message': 'Only project creator can add teams'}
	team_ids = list(dict.fromkeys(team_ids))
	error = _validate_project_teams(db=db, team_ids=team_ids, user_id=user_id)
	if error:
		return error
	_attach_project_teams(db=db, project_id=project_id, team_ids=team_ids, user_id=user_id)
	db.expire(project, ['teams'])
	return {'status': True, 'message': 'Success'}


def remove_teams_from_project(db: Session, project_id: int, team_ids: List[int], user_id: int):
	project = get_just_single_project_by_id(db=db, id=project_id)
	if project is None:
		return {'status': False, 'message': 'Project not found'}
	if project.created_by != user_id:
		return {'status': False, 'message': 'Only project creator can remove teams'}
	links = get_project_teams_by_project_id_team_ids(db=db, project_id=project_id, team_ids=team_ids)
	for link in links:
		delete_project_team(db=db, project_team_id=link.id)
	db.expire(project, ['teams'])
	return {'status': True, 'message': 'Success'}


def update_existing_project(db: Session, id: int = 0, values: Dict = None, user_id: int = None):
	project = get_just_single_project_by_id(db=db, id=id)
	if project is None:
		return {
			'status': False,
			'message': 'Project not found',
		}
	if user_id is not None and project.created_by != user_id:
		return {
			'status': False,
			'message': 'Only project creator can update project',
		}
	values = process_schema_dictionary(info=values or {})
	if 'start_date' in values:
		values['start_date'] = process_date_string(date_str=values['start_date'])
	if 'end_date' in values:
		values['end_date'] = process_date_string(date_str=values['end_date'])
	if values:
		update_project(db=db, id=id, values=values)
	return {
		'status': True,
		'message': 'Success',
	}

def delete_existing_project(db: Session, id: int = 0, user_id: int = None):
	project = get_just_single_project_by_id(db=db, id=id)
	if project is None:
		return {
			'status': False,
			'message': 'Project not found',
		}
	if user_id is not None and project.created_by != user_id:
		return {
			'status': False,
			'message': 'Only project creator can delete project',
		}
	delete_project(db=db, id=id)
	return {
		'status': True,
		'message': 'Success',
	}

def retrieve_projects(db: Session, filters: Dict = None, user_id: int = 0, active: int = 0, current_user_id: int = None):
	filters = dict(filters) if filters else {}
	if active == 1:
		target_uid = current_user_id if current_user_id is not None else user_id
		project_ids = _get_user_member_project_ids(db=db, user_id=target_uid)
		filters['ids'] = project_ids
	elif user_id and user_id > 0:
		filters['created_by'] = user_id
	if current_user_id is not None:
		filters['visible_to_user_id'] = current_user_id
		filters['visible_member_project_ids'] = _get_user_member_project_ids(db=db, user_id=current_user_id)
	data = get_projects(db=db, filters=filters)
	return paginate(data)

def retrieve_single_project(db: Session, id: int = 0, current_user_id: int = None):
	project = get_single_project_by_id(db=db, id=id)
	if project is None:
		return {
			'status': False,
			'message': 'Project not found',
			'data': None
		}
	if current_user_id is not None and project.visibility == 0 and project.created_by != current_user_id:
		member_project_ids = _get_user_member_project_ids(db=db, user_id=current_user_id)
		has_access = project.id in member_project_ids
		if not has_access:
			# Also allow users with a pending/accepted invite to a team on this project
			from models.invites import Invite
			from models.projects_teams import get_teams_by_project
			current_user = get_just_single_user_by_id(db=db, id=current_user_id)
			team_ids = [pt.team_id for pt in get_teams_by_project(db=db, project_id=project.id)]
			if current_user and team_ids:
				invite_match = (
					db.query(Invite.id)
					.filter(
						Invite.team_id.in_(team_ids),
						Invite.email.ilike(current_user.email),
						Invite.status.in_([0, 1]),
						Invite.deleted_at.is_(None),
					)
					.first()
				)
				has_access = invite_match is not None
		if not has_access:
			return {
				'status': False,
				'message': 'Project not found',
				'data': None
			}
	return {
		'status': True,
		'message': 'Success',
		'data': project
	}

def insert_new_role(db: Session, user_id: int, team_id: int, name: str, fee: float = 0.0, description: str = None, icon: str = None):
	team = get_just_single_team_by_id(db=db, team_id=team_id)
	if team is None or team.deleted_at is not None:
		return {
			'status': False,
			'message': 'Team not found',
			'data': None
		}
	else:
		if team.created_by != user_id:
			return {
				'status': False,
				'message': 'Only team creator can create roles',
				'data': None
		}
		else:
			role = create_role(db=db, team_id=team_id, name=name, fee=fee, description=description, icon=icon, status=1)
			return {
				'status': True,
				'message': 'Success',
				'data': role,
			}

def insert_multiple_new_role(db: Session, user_id: int, team_id: int, roles: List[Dict[str, Any]]):
	team = get_just_single_team_by_id(db=db, team_id=team_id)
	if team is None or team.deleted_at is not None:
		return {
			'status': False,
			'message': 'Team not found',
			'data': None
		}
	else:
		if team.created_by != user_id:
			return {
				'status': False,
				'message': 'Only team creator can create roles',
				'data': None
		}
		else:
			resp_roles = []
			if len(roles) > 0:
				for i in range(len(roles)):
					new_role = create_role(db=db, team_id=team_id, name=roles[i]['name'], fee=roles[i]['fee'], description=roles[i].get('description'), icon=roles[i].get('icon'), status=1)
					resp_roles.append(new_role)
			return {
				'status': True,
				'message': 'Success',
				'data': resp_roles,
			}


def update_existing_role(db: Session, user_id: int=0, id: int=0, values: Dict={}):
	role = get_just_single_role_by_id(db=db, id=id)
	if role is None or role.deleted_at is not None:
		return {
			'status': False,
			'message': 'Role not found',
		}
	else:
		team = get_just_single_team_by_id(db=db, team_id=role.team_id)
		if team is None or team.deleted_at is not None:
			return {
				'status': False,
				'message': 'Team not found',
			}
		else:
			if team.created_by != user_id:
				return {
					'status': False,
					'message': 'Only team creator can update roles',
					'data': None
				}
			else:
				values = process_schema_dictionary(info=values)
				update_role(db=db, id=id, values=values)
				return {
					'status': True,
					'message': 'Success',
				}

def delete_existing_role(db: Session, id: int=0, user_id: int = 0):
	role = get_just_single_role_by_id(db=db, id=id)
	if role is None or role.deleted_at is not None:
		return {
			'status': False,
			'message': 'Role not found',
		}
	else:
		team = get_just_single_team_by_id(db=db, team_id=role.team_id)
		if team is None or team.deleted_at is not None:
			return {
				'status': False,
				'message': 'Team not found',
			}
		else:
			if team.created_by != user_id:
				return {
					'status': False,
					'message': 'Only team creator can delete roles',
					'data': None
				}
			else:
				delete_role(db=db, id=id)
				return {
					'status': True,
					'message': 'Success',
				}

def retrieve_roles(db: Session, filters: Dict={}):
	data = get_roles(db=db, filters=filters)
	return paginate(data)

def retrieve_single_role(db: Session, id: int=0):
	role = get_single_role_by_id(db=db, id=id)
	if role is None or role.deleted_at is not None:
		return {
			'status': False,
			'message': 'Role not found',
			'data': None
		}
	else:
		return {
			'status': True,
			'message': 'Success',
			'data': role
		}

def add_user_to_role(db: Session, actor_id: int, user_id: int=0, role_id: int=0, invite_id: int=0):
	role = get_just_single_role_by_id(db=db, id=role_id)
	if role is None or role.deleted_at is not None:
		return {
			'status': False,
			'message': 'Role not found',
		}
	else:
		team = get_just_single_team_by_id(db=db, team_id=role.team_id)
		if team is None or team.deleted_at is not None:
			return {
				'status': False,
				'message': 'Team not found',
			}
		else:
			if team.created_by != actor_id:
				return {
					'status': False,
					'message': 'Only team creator can assign roles',
					'data': None
				}
			else:
				if check_user_has_role(db=db, user_id=user_id, role_id=role_id) == False:
					_assign_or_restore_role_user(db=db, user_id=user_id, role_id=role_id, invite_id=invite_id)
				return {
					'status': True,
					'message': 'Success'
				}

def insert_new_milestone(db: Session, project_id: int, name: str, created_by: int, rank: int, start_date: str, end_date: str, description: str = None, assigned_to: int = None):
	project = get_just_single_project_by_id(db=db, id=project_id)
	if project is None:
		return {
			'status': False,
			'message': 'Project not found',
			'data': None,
		}
	if project.created_by != created_by:
		return {
			'status': False,
			'message': 'Only project creator can create milestones',
			'data': None,
		}
	start_date = process_date_string(date_str=start_date)
	end_date = process_date_string(date_str=end_date)
	milestone = create_milestone(db=db, project_id=project_id, name=name, created_by=created_by, description=description, rank=rank, start_date=start_date, end_date=end_date, assigned_to=assigned_to, status=1)
	return {
		'status': True,
		'message': 'Success',
		'data': milestone,
	}

def update_existing_milestone(db: Session, id: int = 0, values: Dict = None, user_id: int = None):
	milestone = get_single_milestone_by_id(db=db, id=id)
	if milestone is None:
		return {
			'status': False,
			'message': 'Milestone not found',
		}
	if user_id is not None and milestone.created_by != user_id:
		project = get_just_single_project_by_id(db=db, id=milestone.project_id)
		if project is None or project.created_by != user_id:
			return {
				'status': False,
				'message': 'Only project creator can update milestones',
			}
	values = process_schema_dictionary(info=values or {})
	if 'start_date' in values:
		values['start_date'] = process_date_string(date_str=values['start_date'])
	if 'end_date' in values:
		values['end_date'] = process_date_string(date_str=values['end_date'])
	if values:
		update_milestone(db=db, id=id, values=values)
	return {
		'status': True,
		'message': 'Success',
	}

def delete_existing_milestone(db: Session, id: int = 0, user_id: int = None):
	milestone = get_single_milestone_by_id(db=db, id=id)
	if milestone is None:
		return {
			'status': False,
			'message': 'Milestone not found',
		}
	if user_id is not None and milestone.created_by != user_id:
		project = get_just_single_project_by_id(db=db, id=milestone.project_id)
		if project is None or project.created_by != user_id:
			return {
				'status': False,
				'message': 'Only project creator can delete milestones',
			}
	delete_milestone(db=db, id=id)
	return {
		'status': True,
		'message': 'Success',
	}

def retrieve_milestones(db: Session, filters: Dict={}):
	data = get_milestones(db=db, filters=filters)
	return paginate(data)

def retrieve_single_milestone(db: Session, id: int=0):
	milestone = get_single_milestone_by_id(db=db, id=id)
	if milestone is None:
		return {
			'status': False,
			'message': 'Milestone not found',
			'data': None
		}
	else:
		return {
			'status': True,
			'message': 'Success',
			'data': milestone
		}


def send_invite(db: Session, user_id: int = 0, team_id: int = 0, role_id: int = 0, email: str = None, full_name: str = None, message: str = None, background_tasks=None):
	role = get_just_single_role_by_id(db=db, id=role_id)
	if role is None or role.deleted_at is not None or role.team_id != team_id:
		return {
			'status': False,
			'message': 'Role not found',
		}
	team = get_just_single_team_by_id(db=db, team_id=role.team_id)
	if team is None or team.deleted_at is not None:
		return {
			'status': False,
			'message': 'Team not found',
		}
	if team.created_by != user_id:
		return {
			'status': False,
			'message': 'Only team creator can send invites',
			'data': None
		}
	normalized_email = str(email).strip().lower() if email else ""
	if get_invite_by_email_and_team(db=db, email=normalized_email, team_id=team_id, role_id=role_id):
		return {
			'status': False,
			'message': 'Invite has already been sent',
			'data': None,
		}
	recipient_user = get_single_user_by_email(db=db, email=email)
	recipient_user_id = recipient_user.id if recipient_user is not None else None
	from datetime import datetime, timedelta, timezone
	from models.general_settings import get_int_setting
	expiry_hours = get_int_setting(db, "invite_link_expiry_hours", default=168)
	expires_at = datetime.now(timezone.utc) + timedelta(hours=expiry_hours)
	invite = create_invite(db=db, team_id=team_id, role_id=role_id, email=email, sent_by=user_id, full_name=full_name, message=message, user_id=recipient_user_id, status=0, expires_at=expires_at)
	sub_title = f"You have been invited to join {team.name} as a {role.name}"
	recipient_name = "Geeg invitee" if full_name is None else full_name
	msg = f"You have been invited to join {team.name} as a {role.name}, login to the Geeg app or register with this email to accept the invitation."
	_dispatch_email(background_tasks, email=email, title="Team Invitation", sub_title=sub_title, recipient_name=recipient_name, msg=msg)
	return {
		'status': True,
		'message': 'Success',
		'data': invite,
	}


def accept_invite(db: Session, invite_id: int = 0, user_id: int = 0, background_tasks=None):
	invite = get_just_single_invite_by_id(db=db, id=invite_id)
	if invite is None or invite.deleted_at is not None:
		return {
			'status': False,
			'message': 'Invite does not exists',
		}
	if invite.status != 0:
		return {
			'status': False,
			'message': 'Invite already processed',
		}
	recipient_user = get_just_single_user_by_id(db=db, id=user_id)
	if recipient_user is None:
		return {
			'status': False,
			'message': 'Recipient does not exists',
		}
	if recipient_user.email.strip().lower() != invite.email.strip().lower():
		return {
			'status': False,
			'message': 'Invalid invite',
		}
	sender_user = get_just_single_user_by_id(db=db, id=invite.sent_by)
	if sender_user is None:
		return {
			'status': False,
			'message': 'Sender not found',
		}
	team = get_just_single_team_by_id(db=db, team_id=invite.team_id)
	role = get_just_single_role_by_id(db=db, id=invite.role_id)
	if team is None or team.deleted_at is not None or team.status != 1:
		return {
			'status': False,
			'message': 'Team not found or inactive',
		}
	if role is None or role.deleted_at is not None or role.status != 1:
		return {
			'status': False,
			'message': 'Role not found or inactive',
		}
	if check_user_has_role(db=db, user_id=user_id, role_id=invite.role_id):
		return {
			'status': False,
			'message': 'Role already assigned',
		}
	_assign_or_restore_role_user(db=db, user_id=user_id, role_id=invite.role_id, invite_id=invite.id)
	update_invite(db=db, id=invite.id, values={'user_id': user_id, 'status': 1})
	sub_title = f"Your invitation for the {team.name} has been accepted"
	msg = f"{recipient_user.username or recipient_user.email} has accepted the role as {role.name} for the {team.name} team."
	_dispatch_email(background_tasks, email=sender_user.email, title="Team Role Acceptance", sub_title=sub_title, recipient_name=sender_user.username, msg=msg)
	return {
		'status': True,
		'message': 'Success',
	}


def reject_invite(db: Session, invite_id: int = 0, user_id: int = 0, background_tasks=None):
	invite = get_just_single_invite_by_id(db=db, id=invite_id)
	if invite is None or invite.deleted_at is not None:
		return {
			'status': False,
			'message': 'Invite does not exists',
		}
	if invite.status != 0:
		return {
			'status': False,
			'message': 'Invite already processed',
		}
	recipient_user = get_just_single_user_by_id(db=db, id=user_id)
	if recipient_user is None:
		return {
			'status': False,
			'message': 'Recipient does not exists',
		}
	if recipient_user.email.strip().lower() != invite.email.strip().lower():
		return {
			'status': False,
			'message': 'Invalid invite',
		}
	sender_user = get_just_single_user_by_id(db=db, id=invite.sent_by)
	if sender_user is None:
		return {
			'status': False,
			'message': 'Sender not found',
		}
	team = get_just_single_team_by_id(db=db, team_id=invite.team_id)
	role = get_just_single_role_by_id(db=db, id=invite.role_id)
	update_invite(db=db, id=invite.id, values={'status': 2})
	if team is not None and role is not None:
		sub_title = f"Your invitation for the {team.name} has been rejected"
		msg = f"{recipient_user.username or recipient_user.email} has rejected the role as {role.name} for the {team.name} team."
		_dispatch_email(background_tasks, email=sender_user.email, title="Team Role Rejection", sub_title=sub_title, recipient_name=sender_user.username, msg=msg)
	return {
		'status': True,
		'message': 'Success',
	}

def delete_existing_invite(db: Session, id: int=0, user_id: int=0):
	invite = get_just_single_invite_by_id(db=db, id=id)
	if invite is None:
		return {
			'status': False,
			'message': 'Invite does not exists',
		}
	if invite.sent_by != user_id:
		return {
			'status': False,
			'message': 'Invite can only be deleted by creator'
		}
	delete_invite(db=db, id=id)
	return {
		'status': True,
		'message': 'Success',
	}

def retrieve_invites(db: Session, filters: Dict = None):
	data = get_invites(db=db, filters=filters or {})
	return paginate(data)

def retrieve_single_invite(db: Session, id: int = 0, user_id: int = None, user_email: str = None):
	invite = get_single_invite_by_id(db=db, id=id)
	if invite is None:
		return {
			'status': False,
			'message': 'Invite not found',
			'data': None
		}
	if user_id is not None and user_email is not None:
		is_sender = invite.sent_by == user_id
		is_recipient = invite.email.strip().lower() == user_email.strip().lower()
		if not (is_sender or is_recipient):
			return {
				'status': False,
				'message': 'Invite not found',
				'data': None
			}
	return {
		'status': True,
		'message': 'Success',
		'data': invite
	}

def insert_new_team(db: Session, name: str, created_by: int, description: str = None, roles: List[Dict[str, Any]] = None):
	team = create_team(db=db, name=name, created_by=created_by, values={'description': description, 'status': 1})
	for role in roles or []:
		create_role(db=db, team_id=team.id, **role)
	db.expire(team, ['roles'])
	return {'status': True, 'message': 'Success', 'data': team}


def update_existing_team(db: Session, id: int, user_id: int, values: Dict = None):
	team = get_just_single_team_by_id(db=db, team_id=id)
	if team is None or team.deleted_at is not None:
		return {'status': False, 'message': 'Team not found'}
	if team.created_by != user_id:
		return {'status': False, 'message': 'Only team creator can update teams'}
	values = process_schema_dictionary(info=values or {})
	if values:
		update_team(db=db, team_id=id, values=values)
	return {'status': True, 'message': 'Success'}


def delete_existing_team(db: Session, id: int, user_id: int):
	team = get_just_single_team_by_id(db=db, team_id=id)
	if team is None or team.deleted_at is not None:
		return {'status': False, 'message': 'Team not found'}
	if team.created_by != user_id:
		return {'status': False, 'message': 'Only team creator can delete teams'}
	delete_team(db=db, team_id=id)
	return {'status': True, 'message': 'Success'}


def retrieve_teams(db: Session, filters: Dict = None):
	return paginate(get_teams(db=db, filters=filters or {}))


def retrieve_single_team(db: Session, id: int):
	team = get_single_team_by_id(db=db, team_id=id)
	if team is None or team.deleted_at is not None:
		return {'status': False, 'message': 'Team not found', 'data': None}
	return {'status': True, 'message': 'Success', 'data': team}
