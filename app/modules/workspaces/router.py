import uuid

from fastapi import APIRouter

from app.core.schemas import ERROR_RESPONSES, OkResponse
from app.modules.auth.deps import AuthUser, DbDep, SettingsDep
from app.modules.workspaces import service
from app.modules.workspaces.schemas import (
    InviteIn,
    InviteInfo,
    InviteOut,
    MembersOut,
    RoleIn,
    WorkspaceOut,
)

router = APIRouter(tags=["workspaces"], responses=ERROR_RESPONSES)


@router.get("/workspaces", response_model=list[WorkspaceOut])
async def list_workspaces(user: AuthUser, db: DbDep) -> list[WorkspaceOut]:
    return await service.list_workspaces(db, user.id)


@router.get("/workspaces/{workspace_id}/members", response_model=MembersOut)
async def members(workspace_id: uuid.UUID, user: AuthUser, db: DbDep) -> MembersOut:
    return await service.list_members(db, workspace_id, user.id)


@router.post("/workspaces/{workspace_id}/invites", response_model=InviteOut, status_code=201)
async def invite(
    workspace_id: uuid.UUID, data: InviteIn, user: AuthUser, db: DbDep, settings: SettingsDep
) -> InviteOut:
    """Invite someone by email (owners only). The email is mocked: the link is logged + returned."""
    return await service.create_invite(db, workspace_id, user.id, data, settings)


@router.delete("/workspaces/{workspace_id}/invites/{invite_id}", response_model=OkResponse)
async def revoke_invite(
    workspace_id: uuid.UUID, invite_id: uuid.UUID, user: AuthUser, db: DbDep
) -> OkResponse:
    await service.revoke_invite(db, workspace_id, invite_id, user.id)
    return OkResponse()


@router.patch("/workspaces/{workspace_id}/members/{member_id}", response_model=OkResponse)
async def change_role(
    workspace_id: uuid.UUID, member_id: uuid.UUID, data: RoleIn, user: AuthUser, db: DbDep
) -> OkResponse:
    await service.change_role(db, workspace_id, member_id, data.role, user.id)
    return OkResponse()


@router.delete("/workspaces/{workspace_id}/members/{member_id}", response_model=OkResponse)
async def remove_member(
    workspace_id: uuid.UUID, member_id: uuid.UUID, user: AuthUser, db: DbDep
) -> OkResponse:
    await service.remove_member(db, workspace_id, member_id, user.id)
    return OkResponse()


@router.get("/invites/{token}", response_model=InviteInfo)
async def invite_info(token: str, db: DbDep) -> InviteInfo:
    return await service.invite_info(db, token)


@router.post("/invites/{token}/accept", response_model=WorkspaceOut)
async def accept_invite(token: str, user: AuthUser, db: DbDep) -> WorkspaceOut:
    workspace_id = await service.accept_invite(db, token, user.id)
    workspaces = await service.list_workspaces(db, user.id)
    return next(w for w in workspaces if w.id == workspace_id)
