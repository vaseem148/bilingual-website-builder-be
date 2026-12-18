"""Imports every ORM model so `Base.metadata` is complete (Alembic, tests, seeding)."""

from app.ai.models import Generation
from app.core.db import Base
from app.core.jobs import Job
from app.modules.auth.models import RefreshToken, User, WsTicket
from app.modules.insights.models import Lead, PageView
from app.modules.media.models import MediaAsset
from app.modules.publishing.models import SiteVersion
from app.modules.sites.models import Page, PageRevision, Site
from app.modules.workspaces.models import Invite, Membership, Workspace

__all__ = [
    "Base",
    "Generation",
    "Invite",
    "Job",
    "Lead",
    "MediaAsset",
    "Membership",
    "Page",
    "PageRevision",
    "PageView",
    "RefreshToken",
    "Site",
    "SiteVersion",
    "User",
    "Workspace",
    "WsTicket",
]
