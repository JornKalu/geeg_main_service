from typing import Optional, List, Dict
from pydantic import BaseModel, EmailStr, Field, PositiveInt
from datetime import datetime
from .user import UserMainModel, WalletModel, WalletCurrencyModel

class RoleUserModel(BaseModel):
	id: int
	role_id: Optional[int] = None
	user_id: Optional[int] = None
	invite_id: Optional[int] = None
	status: Optional[int] = None
	user: Optional[UserMainModel] = None

	class Config:
		from_attributes = True

class RoleModel(BaseModel):
	id: int
	team_id: Optional[int] = None
	name: Optional[str] = None
	description: Optional[str] = None
	icon: Optional[str] = None
	fee: Optional[float] = None
	status: Optional[int] = None
	role_users: Optional[List[RoleUserModel]] = None
	created_at: Optional[datetime] = None

	class Config:
		from_attributes = True


class TeamModel(BaseModel):
	roles: List[RoleModel] = Field(default_factory=list)
	id: int
	name: str
	description: Optional[str] = None
	status: int
	created_by: int
	created_at: Optional[datetime] = None
	updated_at: Optional[datetime] = None
	deleted_at: Optional[datetime] = None

	model_config = {'from_attributes': True}


class MilestoneModel(BaseModel):
	id: int
	project_id: Optional[int] = None
	name: Optional[str] = None
	description: Optional[str] = None
	rank: Optional[int] = None
	start_date: Optional[datetime] = None
	end_date: Optional[datetime] = None
	status: Optional[int] = None
	assigned_to: Optional[int] = None
	created_by: Optional[int] = None
	created_at: Optional[datetime] = None

	class Config:
		from_attributes = True

class ProjectModel(BaseModel):
	id: int
	currency_id: Optional[int] = None
	name: Optional[str] = None
	description: Optional[str] = None
	start_date: Optional[datetime] = None
	end_date: Optional[datetime] = None
	total_fee: Optional[float] = None
	tag: Optional[str] = None
	status: Optional[int] = None
	visibility: Optional[int] = None
	created_by: Optional[int] = None
	created_at: Optional[datetime] = None
	progress: Optional[int] = 0
	currency: Optional[WalletCurrencyModel] = None
	wallet: Optional[WalletModel] = None
	milestones: Optional[List[MilestoneModel]] = None
	creator: Optional[UserMainModel] = None
	teams: List[TeamModel] = Field(default_factory=list)

	class Config:
		from_attributes = True


class CreateTeamRoleModel(BaseModel):
	name: str
	fee: float
	description: Optional[str] = None
	icon: Optional[str] = None

	class Config:
		from_attributes = True

class ProjectTeamsModel(BaseModel):
	team_ids: List[PositiveInt] = Field(..., min_length=1)


class CreateProjectModel(BaseModel):
	team_ids: List[PositiveInt] = Field(default_factory=list)
	currency_id: int
	name: str
	start_date: str
	end_date: str
	total_fee: float
	description: Optional[str] = None
	visibility: Optional[int] = 0
	tag: Optional[str] = None

	class Config:
		from_attributes = True

class UpdateProjectModel(BaseModel):
	name: Optional[str] = None
	total_fee: Optional[float] = None
	description: Optional[str] = None
	visibility: Optional[int] = None
	tag: Optional[str] = None
	start_date: Optional[str] = None
	end_date: Optional[str] = None

	class Config:
		from_attributes = True


class ProjectResponseModel(BaseModel):
	status: bool
	message: str
	data: Optional[ProjectModel] = None

	class Config:
		from_attributes = True

class CreateRoleModel(BaseModel):
	team_id: int
	name: str
	fee: float
	description: Optional[str] = None
	icon: Optional[str] = None

	class Config:
		from_attributes = True

class UpdateRoleModel(BaseModel):
	name: Optional[str] = None
	fee: Optional[float] = None
	description: Optional[str] = None
	icon: Optional[str] = None

	class Config:
		from_attributes = True

class CreateMultipleRoleModel(BaseModel):
	team_id: int
	roles: List[CreateTeamRoleModel] = Field(default_factory=list, description="List of roles to be created with the team")

	class Config:
		from_attributes = True

class RoleResponseModel(BaseModel):
	status: bool
	message: str
	data: Optional[RoleModel] = None

	class Config:
		from_attributes = True

class MultipleRoleResponseModel(BaseModel):
	status: bool
	message: str
	data: Optional[List[RoleModel]] = None

	class Config:
		from_attributes = True

class CreateMilestoneModel(BaseModel):
	project_id: int
	name: str
	rank: int
	start_date: str
	end_date: str
	description: Optional[str] = None
	assigned_to: Optional[int] = None

	class Config:
		from_attributes = True

class UpdateMilestoneModel(BaseModel):
	name: Optional[str] = None
	rank: Optional[int] = None
	start_date: Optional[str] = None
	end_date: Optional[str] = None
	description: Optional[str] = None
	assigned_to: Optional[int] = None

	class Config:
		from_attributes = True

class MilestoneResponseModel(BaseModel):
	status: bool
	message: str
	data: Optional[MilestoneModel] = None

	class Config:
		from_attributes = True

class AddUserToRoleModel(BaseModel):
	user_id: int
	role_id: int
	invite_id: Optional[int] = 0

	class Config:
		from_attributes = True


class InviteModel(BaseModel):
	id: int
	user_id: Optional[int] = None
	team_id: Optional[int] = None
	role_id: Optional[int] = None
	email: Optional[str] = None
	full_name: Optional[str] = None
	message: Optional[str] = None
	token: Optional[str] = None
	expires_at: Optional[datetime] = None
	status: Optional[int] = None
	sent_by: Optional[int] = None
	created_at: Optional[datetime] = None
	team: Optional[TeamModel] = None
	role: Optional[RoleModel] = None

	class Config:
		from_attributes = True

class InviteResponseModel(BaseModel):
	status: bool
	message: str
	data: Optional[InviteModel] = None

	class Config:
		from_attributes = True

class SendInviteModel(BaseModel):
	team_id: int
	role_id: int
	email: EmailStr
	full_name: Optional[str] = None
	message: Optional[str] = None

	class Config:
		from_attributes = True

class AcceptInviteModel(BaseModel):
	invite_id: int

	class Config:
		from_attributes = True

class RejectInviteModel(BaseModel):
	invite_id: int

	class Config:
		from_attributes = True

class CreateTeamModel(BaseModel):
	roles: List[CreateTeamRoleModel] = Field(default_factory=list)
	name: str = Field(..., min_length=1, max_length=200)
	description: Optional[str] = None


class UpdateTeamModel(BaseModel):
	name: Optional[str] = Field(None, min_length=1, max_length=200)
	description: Optional[str] = None
	status: Optional[int] = Field(None, ge=0, le=1)


class TeamResponseModel(BaseModel):
	status: bool
	message: str
	data: Optional[TeamModel] = None

	model_config = {'from_attributes': True}


class CreatePokeModel(BaseModel):
	role_id: PositiveInt
	message: Optional[str] = None


class RespondPokeModel(BaseModel):
	action: str = Field(..., pattern="^(approve|decline)$")


class PokeModel(BaseModel):
	id: int
	project_id: int
	role_id: int
	user_id: int
	message: Optional[str] = None
	status: int
	created_at: Optional[datetime] = None
	user: Optional[UserMainModel] = None
	role: Optional[RoleModel] = None

	model_config = {'from_attributes': True}


class PokeResponseModel(BaseModel):
	status: bool
	message: str
	data: Optional[PokeModel] = None

	model_config = {'from_attributes': True}


class ReuseProjectModel(BaseModel):
	name: Optional[str] = None
	description: Optional[str] = None
	start_date: Optional[str] = None
	end_date: Optional[str] = None
	total_fee: Optional[float] = None
	visibility: Optional[int] = None
	tag: Optional[str] = None
	roles: Optional[List[CreateTeamRoleModel]] = None
	carry_over_user_ids: List[PositiveInt] = Field(default_factory=list)


class AcceptInviteByTokenModel(BaseModel):
	token: str = Field(..., min_length=1)


class CreateGuestClaimModel(BaseModel):
	team_id: PositiveInt
	role_id: PositiveInt
	guest_name: Optional[str] = None
	guest_email: Optional[EmailStr] = None
	guest_phone: Optional[str] = None


class SubmitGuestBankDetailsModel(BaseModel):
	bank_code: str = Field(..., min_length=1)
	bank_name: str = Field(..., min_length=1)
	account_number: str = Field(..., min_length=1)
	guest_name: Optional[str] = None
	guest_email: Optional[EmailStr] = None
	guest_phone: Optional[str] = None


class GuestClaimModel(BaseModel):
	id: int
	project_id: int
	team_id: int
	role_id: int
	claim_token: str
	guest_name: Optional[str] = None
	guest_email: Optional[str] = None
	guest_phone: Optional[str] = None
	bank_code: Optional[str] = None
	bank_name: Optional[str] = None
	account_number: Optional[str] = None
	account_name: Optional[str] = None
	status: int
	expires_at: Optional[datetime] = None
	created_at: Optional[datetime] = None

	model_config = {'from_attributes': True}


class GuestClaimResponseModel(BaseModel):
	status: bool
	message: str
	data: Optional[GuestClaimModel] = None

	model_config = {'from_attributes': True}
