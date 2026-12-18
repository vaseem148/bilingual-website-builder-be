"""Workspaces, members and invitations."""

import uuid
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import Database
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.security import new_opaque_token, token_hash
from app.modules.auth.models import User
from app.modules.sites.models import Site
from app.modules.workspaces.access import require_workspace
from app.modules.workspaces.models import Invite, Membership, Role, Workspace
from app.modules.workspaces.schemas import (
    InviteIn,
    InviteInfo,
    InviteOut,
    MemberOut,
    MembersOut,
    WorkspaceOut,
)

log = structlog.get_logger("workspaces")


async def list_workspaces(db: Database, user_id: uuid.UUID) -> list[WorkspaceOut]:
    sites = (
        select(Site.workspace_id, func.count().label("n")).group_by(Site.workspace_id).subquery()
    )
    members = (
        select(Membership.workspace_id, func.count().label("n"))
        .group_by(Membership.workspace_id)
        .subquery()
    )
    async with db.session() as session:
        rows = (
            await session.execute(
                select(
                    Workspace.id,
                    Workspace.name,
                    Membership.role,
                    func.coalesce(sites.c.n, 0),
                    func.coalesce(members.c.n, 0),
                )
                .join(Membership, Membership.workspace_id == Workspace.id)
                .outerjoin(sites, sites.c.workspace_id == Workspace.id)
                .outerjoin(members, members.c.workspace_id == Workspace.id)
                .where(Membership.user_id == user_id)
                .order_by(Workspace.created_at)
            )
        ).all()
    return [
        WorkspaceOut(id=r[0], name=r[1], role=r[2], site_count=r[3], member_count=r[4])
        for r in rows
    ]


async def list_members(db: Database, workspace_id: uuid.UUID, user_id: uuid.UUID) -> MembersOut:
    async with db.session() as session:
        role = await require_workspace(session, workspace_id, user_id)
        rows = (
            await session.execute(
                select(Membership, User)
                .join(User, User.id == Membership.user_id)
                .where(Membership.workspace_id == workspace_id)
                .order_by(Membership.created_at)
            )
        ).all()
        invites: list[Invite] = []
        if role == Role.OWNER:
            invites = list(
                (
                    await session.scalars(
                        select(Invite)
                        .where(
                            Invite.workspace_id == workspace_id,
                            Invite.accepted_at.is_(None),
                            Invite.revoked_at.is_(None),
                        )
                        .order_by(Invite.created_at.desc())
                    )
                ).all()
            )
    return MembersOut(
        members=[
            MemberOut(
                user_id=u.id,
                name=u.name,
                email=u.email,
                color=u.color,
                role=m.role,
                joined_at=m.created_at,
            )
            for m, u in rows
        ],
        invites=[InviteOut.model_validate(i) for i in invites],
    )


async def create_invite(
    db: Database, workspace_id: uuid.UUID, user_id: uuid.UUID, data: InviteIn, settings: Settings
) -> InviteOut:
    raw = new_opaque_token()
    email = data.email.lower()
    async with db.session() as session, session.begin():
        await require_workspace(session, workspace_id, user_id, Role.OWNER)
        already = await session.scalar(
            select(func.count())
            .select_from(Membership)
            .join(User, User.id == Membership.user_id)
            .where(Membership.workspace_id == workspace_id, User.email == email)
        )
        if already:
            raise Conflict("ALREADY_MEMBER", "This person is already a member of the workspace")
        invite = Invite(
            workspace_id=workspace_id,
            email=email,
            role=data.role,
            token_hash=token_hash(raw),
            invited_by=user_id,
            expires_at=datetime.now(UTC) + timedelta(days=settings.invite_ttl_days),
        )
        session.add(invite)
        await session.flush()
        out = InviteOut.model_validate(invite)
    out.link = f"/en/invite/{raw}"
    # Mock email: a real deployment would hand this to an email provider.
    log.info("mock_email_invite", to=email, role=data.role.value, link=out.link)
    return out


async def revoke_invite(
    db: Database, workspace_id: uuid.UUID, invite_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    async with db.session() as session, session.begin():
        await require_workspace(session, workspace_id, user_id, Role.OWNER)
        invite = await session.get(Invite, invite_id)
        if invite is None or invite.workspace_id != workspace_id:
            raise NotFound("Invite")
        invite.revoked_at = datetime.now(UTC)


def _invite_status(invite: Invite) -> str:
    if invite.revoked_at:
        return "revoked"
    if invite.accepted_at:
        return "accepted"
    if invite.expires_at <= datetime.now(UTC):
        return "expired"
    return "pending"


async def _invite_by_token(session: AsyncSession, raw: str, *, lock: bool = False) -> Invite:
    stmt = select(Invite).where(Invite.token_hash == token_hash(raw))
    if lock:
        stmt = stmt.with_for_update()
    invite = (await session.execute(stmt)).scalar_one_or_none()
    if invite is None:
        raise NotFound("Invite")
    return invite


async def invite_info(db: Database, raw: str) -> InviteInfo:
    async with db.session() as session:
        invite = await _invite_by_token(session, raw)
        workspace = await session.get(Workspace, invite.workspace_id)
        assert workspace is not None
    return InviteInfo(
        workspace_name=workspace.name,
        email=invite.email,
        role=invite.role,
        status=_invite_status(invite),
    )


async def accept_invite(db: Database, raw: str, user_id: uuid.UUID) -> uuid.UUID:
    async with db.session() as session, session.begin():
        invite = await _invite_by_token(session, raw, lock=True)
        status = _invite_status(invite)
        if status != "pending":
            raise AppError("INVITE_" + status.upper(), f"This invitation is {status}", 410)
        user = await session.get(User, user_id)
        assert user is not None
        if user.email.lower() != invite.email:
            raise Forbidden("This invitation was sent to a different email address")
        existing = await session.get(Membership, (invite.workspace_id, user_id))
        if existing is None:
            session.add(
                Membership(workspace_id=invite.workspace_id, user_id=user_id, role=invite.role)
            )
        invite.accepted_at = datetime.now(UTC)
        return invite.workspace_id


async def _owner_count(session: AsyncSession, workspace_id: uuid.UUID) -> int:
    count: int = (
        await session.scalar(
            select(func.count())
            .select_from(Membership)
            .where(Membership.workspace_id == workspace_id, Membership.role == Role.OWNER)
        )
        or 0
    )
    return count


async def change_role(
    db: Database, workspace_id: uuid.UUID, member_id: uuid.UUID, role: Role, user_id: uuid.UUID
) -> None:
    async with db.session() as session, session.begin():
        await require_workspace(session, workspace_id, user_id, Role.OWNER)
        member = await session.get(Membership, (workspace_id, member_id), with_for_update=True)
        if member is None:
            raise NotFound("Member")
        if (
            member.role == Role.OWNER
            and role != Role.OWNER
            and await _owner_count(session, workspace_id) <= 1
        ):
            raise Conflict("LAST_OWNER", "A workspace needs at least one owner")
        member.role = role


async def remove_member(
    db: Database, workspace_id: uuid.UUID, member_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    async with db.session() as session, session.begin():
        minimum = Role.VIEWER if member_id == user_id else Role.OWNER
        await require_workspace(session, workspace_id, user_id, minimum)
        member = await session.get(Membership, (workspace_id, member_id), with_for_update=True)
        if member is None:
            raise NotFound("Member")
        if member.role == Role.OWNER and await _owner_count(session, workspace_id) <= 1:
            raise Conflict("LAST_OWNER", "A workspace needs at least one owner")
        await session.delete(member)
