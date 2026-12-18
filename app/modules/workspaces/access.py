"""Role checks, enforced in the service layer (routers only authenticate).

Rules: viewers can read everything in their workspace; editors can also edit drafts, translate,
upload media and publish or roll back; owners can also manage members, site settings and deletion.
Non-members get 404 rather than 403, so ids of other workspaces' sites leak nothing.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Forbidden, NotFound
from app.modules.sites.models import Page, Site
from app.modules.workspaces.models import ROLE_RANK, Membership, Role


def _check(role: Role, minimum: Role) -> None:
    if ROLE_RANK[role] < ROLE_RANK[minimum]:
        raise Forbidden(f"This action needs the {minimum.value} role (you are {role.value})")


async def role_in(
    session: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> Role | None:
    role: Role | None = await session.scalar(
        select(Membership.role).where(
            Membership.workspace_id == workspace_id, Membership.user_id == user_id
        )
    )
    return role


async def require_workspace(
    session: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, minimum: Role = Role.VIEWER
) -> Role:
    role = await role_in(session, workspace_id, user_id)
    if role is None:
        raise NotFound("Workspace")
    _check(role, minimum)
    return role


async def require_site(
    session: AsyncSession,
    site_id: uuid.UUID,
    user_id: uuid.UUID,
    minimum: Role = Role.VIEWER,
    *,
    lock: bool = False,
) -> tuple[Site, Role]:
    """Load a site the user can access. `lock=True` takes a row lock (FOR UPDATE) on the site."""
    stmt = (
        select(Site, Membership.role)
        .join(Membership, Membership.workspace_id == Site.workspace_id)
        .where(Site.id == site_id, Membership.user_id == user_id)
    )
    if lock:
        stmt = stmt.with_for_update(of=Site)
    row = (await session.execute(stmt)).one_or_none()
    if row is None:
        raise NotFound("Site")
    site, role = row
    _check(role, minimum)
    return site, role


async def require_page(
    session: AsyncSession, page_id: uuid.UUID, user_id: uuid.UUID, minimum: Role = Role.VIEWER
) -> tuple[Page, Site, Role]:
    row = (
        await session.execute(
            select(Page, Site, Membership.role)
            .join(Site, Site.id == Page.site_id)
            .join(Membership, Membership.workspace_id == Site.workspace_id)
            .where(Page.id == page_id, Membership.user_id == user_id)
        )
    ).one_or_none()
    if row is None:
        raise NotFound("Page")
    page, site, role = row
    _check(role, minimum)
    return page, site, role
