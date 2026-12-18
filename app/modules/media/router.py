import uuid
from typing import Literal

from fastapi import APIRouter, Response, UploadFile

from app.blocks.localized import LocalizedText
from app.core.schemas import ERROR_RESPONSES, OkResponse
from app.modules.auth.deps import AuthUser, DbDep, LimiterDep, SettingsDep
from app.modules.media import service
from app.modules.media.service import MediaOut

router = APIRouter(tags=["media"], responses=ERROR_RESPONSES)


@router.get("/workspaces/{workspace_id}/media", response_model=list[MediaOut])
async def list_media(workspace_id: uuid.UUID, user: AuthUser, db: DbDep) -> list[MediaOut]:
    return await service.list_media(db, workspace_id, user.id)


@router.post("/workspaces/{workspace_id}/media", response_model=MediaOut, status_code=201)
async def upload(
    workspace_id: uuid.UUID,
    file: UploadFile,
    user: AuthUser,
    db: DbDep,
    settings: SettingsDep,
    limiter: LimiterDep,
) -> MediaOut:
    """Upload an image (JPEG, PNG, WebP or GIF, max 5 MB). Stored as WebP at 1600 and 640 px."""
    limiter.hit(f"upload:{user.id}", capacity=30, per_seconds=600)
    data = await file.read(settings.media_max_bytes + 1)
    return await service.upload(db, workspace_id, user.id, file.filename or "image", data, settings)


@router.patch("/media/{asset_id}", response_model=MediaOut)
async def update_alt(
    asset_id: uuid.UUID, alt: LocalizedText, user: AuthUser, db: DbDep
) -> MediaOut:
    """Default alt text (both languages) used when the image is inserted into a page."""
    return await service.update_alt(db, asset_id, user.id, alt)


@router.delete("/media/{asset_id}", response_model=OkResponse)
async def delete(asset_id: uuid.UUID, user: AuthUser, db: DbDep) -> OkResponse:
    await service.delete(db, asset_id, user.id)
    return OkResponse()


@router.get(
    "/media/{asset_id}/{size}.webp",
    response_class=Response,
    responses={200: {"content": {"image/webp": {}}}},
)
async def serve(asset_id: uuid.UUID, size: Literal["lg", "sm"], db: DbDep) -> Response:
    data = await service.read_bytes(db, asset_id, size)
    return Response(
        content=data,
        media_type="image/webp",
        headers={
            # A new upload gets a new id, so every URL is immutable and can be cached forever.
            "Cache-Control": "public, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )
