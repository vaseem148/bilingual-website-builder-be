import uuid

from fastapi import APIRouter

from app.core.schemas import ERROR_RESPONSES, ErrorResponse, OkResponse
from app.modules.auth.deps import AuthUser, DbDep, SettingsDep
from app.modules.sites import service
from app.modules.sites.schemas import (
    DraftSave,
    DraftSaved,
    PageCreate,
    PageOrder,
    PageOut,
    PageUpdate,
    RestoreIn,
    RevisionDetail,
    RevisionOut,
    SiteCreate,
    SiteOut,
    SiteSummary,
    SiteUpdate,
)

router = APIRouter(tags=["sites"], responses=ERROR_RESPONSES)


@router.get("/workspaces/{workspace_id}/sites", response_model=list[SiteSummary])
async def list_sites(workspace_id: uuid.UUID, user: AuthUser, db: DbDep) -> list[SiteSummary]:
    return await service.list_sites(db, workspace_id, user.id)


@router.post("/workspaces/{workspace_id}/sites", response_model=SiteOut, status_code=201)
async def create_site(
    workspace_id: uuid.UUID, data: SiteCreate, user: AuthUser, db: DbDep
) -> SiteOut:
    """Create a blank site, or one from a template (`templateId`)."""
    return await service.create_site(db, workspace_id, user, data)


@router.get("/sites/{site_id}", response_model=SiteOut)
async def get_site(site_id: uuid.UUID, user: AuthUser, db: DbDep) -> SiteOut:
    return await service.get_site(db, site_id, user.id)


@router.patch("/sites/{site_id}", response_model=SiteOut)
async def update_site(site_id: uuid.UUID, data: SiteUpdate, user: AuthUser, db: DbDep) -> SiteOut:
    """Theme, SEO and glossary (editors); name, address and default language (owners)."""
    return await service.update_site(db, site_id, user, data)


@router.delete("/sites/{site_id}", response_model=OkResponse)
async def delete_site(site_id: uuid.UUID, user: AuthUser, db: DbDep) -> OkResponse:
    await service.delete_site(db, site_id, user.id)
    return OkResponse()


@router.post("/sites/{site_id}/pages", response_model=PageOut, status_code=201)
async def create_page(
    site_id: uuid.UUID, data: PageCreate, user: AuthUser, db: DbDep, settings: SettingsDep
) -> PageOut:
    return await service.create_page(db, site_id, user, data, settings)


@router.put("/sites/{site_id}/pages/order", response_model=OkResponse)
async def reorder_pages(
    site_id: uuid.UUID, data: PageOrder, user: AuthUser, db: DbDep
) -> OkResponse:
    await service.reorder_pages(db, site_id, user.id, data.page_ids)
    return OkResponse()


@router.get("/pages/{page_id}", response_model=PageOut)
async def get_page(page_id: uuid.UUID, user: AuthUser, db: DbDep) -> PageOut:
    return await service.get_page(db, page_id, user.id)


@router.patch("/pages/{page_id}", response_model=PageOut)
async def update_page(page_id: uuid.UUID, data: PageUpdate, user: AuthUser, db: DbDep) -> PageOut:
    return await service.update_page(db, page_id, user, data.slug)


@router.delete("/pages/{page_id}", response_model=OkResponse)
async def delete_page(page_id: uuid.UUID, user: AuthUser, db: DbDep) -> OkResponse:
    await service.delete_page(db, page_id, user.id)
    return OkResponse()


@router.put(
    "/pages/{page_id}/draft",
    response_model=DraftSaved,
    responses={409: {"model": ErrorResponse, "description": "REVISION_CONFLICT"}},
)
async def save_draft(
    page_id: uuid.UUID, data: DraftSave, user: AuthUser, db: DbDep, settings: SettingsDep
) -> DraftSaved:
    """Autosave. `baseRevision` must equal the stored revision, otherwise 409 REVISION_CONFLICT
    with `details.currentRevision` (reload, or overwrite by saving again on that revision)."""
    return await service.save_draft(
        db, page_id, user, data.base_revision, data.document, settings, client_id=data.client_id
    )


@router.get("/pages/{page_id}/history", response_model=list[RevisionOut])
async def history(page_id: uuid.UUID, user: AuthUser, db: DbDep) -> list[RevisionOut]:
    return await service.history(db, page_id, user.id)


@router.get("/pages/{page_id}/history/{revision}", response_model=RevisionDetail)
async def revision(page_id: uuid.UUID, revision: int, user: AuthUser, db: DbDep) -> RevisionDetail:
    return await service.revision_detail(db, page_id, revision, user.id)


@router.post("/pages/{page_id}/history/{revision}/restore", response_model=DraftSaved)
async def restore(
    page_id: uuid.UUID,
    revision: int,
    data: RestoreIn,
    user: AuthUser,
    db: DbDep,
    settings: SettingsDep,
) -> DraftSaved:
    return await service.restore_revision(db, page_id, revision, data.base_revision, user, settings)
