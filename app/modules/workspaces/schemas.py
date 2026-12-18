import uuid
from datetime import datetime

from pydantic import EmailStr, Field

from app.core.schemas import ApiModel
from app.modules.workspaces.models import Role


class WorkspaceOut(ApiModel):
    id: uuid.UUID
    name: str
    role: Role
    site_count: int
    member_count: int


class MemberOut(ApiModel):
    user_id: uuid.UUID
    name: str
    email: str
    color: str
    role: Role
    joined_at: datetime


class InviteIn(ApiModel):
    email: EmailStr
    role: Role = Role.EDITOR


class InviteOut(ApiModel):
    id: uuid.UUID
    email: str
    role: Role
    expires_at: datetime
    accepted_at: datetime | None = None
    link: str | None = Field(
        default=None, description="Relative link to the web app; only returned once, at creation"
    )


class MembersOut(ApiModel):
    members: list[MemberOut]
    invites: list[InviteOut]


class RoleIn(ApiModel):
    role: Role


class InviteInfo(ApiModel):
    workspace_name: str
    email: str
    role: Role
    status: str = Field(description="pending | accepted | expired | revoked")
