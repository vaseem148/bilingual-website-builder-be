"""Media library: uploads are checked, re-encoded to WebP at two widths and stored in Postgres.

Re-encoding (rather than storing what the browser sent) strips EXIF/GPS metadata, neutralises
polyglot files and caps the stored size. Pillow's decompression-bomb guard is on.
"""

import asyncio
import io
import uuid
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageOps
from sqlalchemy import select

from app.blocks.localized import LocalizedText
from app.core.config import Settings
from app.core.db import Database
from app.core.errors import AppError, NotFound
from app.core.schemas import ApiModel
from app.modules.media.models import MediaAsset
from app.modules.workspaces.access import require_workspace
from app.modules.workspaces.models import Role

Image.MAX_IMAGE_PIXELS = 40_000_000
ACCEPTED_FORMATS = {"JPEG", "PNG", "WEBP", "GIF"}
LARGE_WIDTH = 1600
SMALL_WIDTH = 640
MAX_HEIGHT = 16_000  # WebP itself ends at 16,383 pixels
WEBP_QUALITY = 82


class MediaOut(ApiModel):
    id: uuid.UUID
    url: str
    small_url: str
    width: int
    height: int
    filename: str
    alt: LocalizedText
    external: bool
    size: int


def media_url(asset_id: uuid.UUID, size: str) -> str:
    # Relative on purpose: the browser loads it through the web app's /api proxy.
    return f"/api/media/{asset_id}/{size}.webp"


def to_out(asset: MediaAsset) -> MediaOut:
    external = asset.source_url is not None
    return MediaOut(
        id=asset.id,
        url=asset.source_url or media_url(asset.id, "lg"),
        small_url=(asset.source_url or "").replace("w=1600", "w=640") or media_url(asset.id, "sm"),
        width=asset.width,
        height=asset.height,
        filename=asset.filename,
        alt=LocalizedText.model_validate(asset.alt or {}),
        external=external,
        size=asset.size_large,
    )


@dataclass(frozen=True)
class Processed:
    large: bytes
    small: bytes
    width: int
    height: int


def _encode(image: Image.Image, width: int) -> bytes:
    copy = image.copy()
    copy.thumbnail((width, MAX_HEIGHT), Image.Resampling.LANCZOS)  # never enlarges
    buffer = io.BytesIO()
    copy.save(buffer, "WEBP", quality=WEBP_QUALITY, method=4)
    return buffer.getvalue()


def process_image(data: bytes) -> Processed:
    """Validate the bytes really are an image we accept, then produce two WebP renditions."""
    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.format not in ACCEPTED_FORMATS:
                raise AppError("UNSUPPORTED_FILE", "Upload a JPEG, PNG, WebP or GIF image", 415)
            probe.verify()
        image: Image.Image = Image.open(io.BytesIO(data))
        image.seek(0)
        image = ImageOps.exif_transpose(image)
        image = image.convert("RGBA" if image.mode in ("RGBA", "LA", "P") else "RGB")
    except AppError:
        raise
    except Exception as exc:
        # The decoders answer a damaged file with many kinds of errors: OSError, SyntaxError,
        # ValueError, struct.error … All of them mean the same to the person who uploads it.
        raise AppError("UNSUPPORTED_FILE", "This file is not a readable image", 415) from exc
    large = _encode(image, LARGE_WIDTH)
    small = _encode(image, SMALL_WIDTH)
    with Image.open(io.BytesIO(large)) as stored:
        width, height = stored.size
    return Processed(large=large, small=small, width=width, height=height)


async def upload(
    db: Database,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    filename: str,
    data: bytes,
    settings: Settings,
) -> MediaOut:
    if len(data) > settings.media_max_bytes:
        raise AppError(
            "FILE_TOO_LARGE",
            f"Images must be {settings.media_max_bytes // (1024 * 1024)} MB or smaller",
            413,
        )
    async with db.session() as session:
        await require_workspace(session, workspace_id, user_id, Role.EDITOR)
    processed = await asyncio.to_thread(process_image, data)
    async with db.session() as session, session.begin():
        asset = MediaAsset(
            workspace_id=workspace_id,
            uploaded_by=user_id,
            filename=filename[:200] or "image",
            width=processed.width,
            height=processed.height,
            bytes_large=processed.large,
            bytes_small=processed.small,
            size_large=len(processed.large),
            alt={},
        )
        session.add(asset)
        await session.flush()
        return to_out(asset)


async def list_media(db: Database, workspace_id: uuid.UUID, user_id: uuid.UUID) -> list[MediaOut]:
    async with db.session() as session:
        await require_workspace(session, workspace_id, user_id)
        assets = (
            await session.scalars(
                select(MediaAsset)
                .where(MediaAsset.workspace_id == workspace_id)
                .order_by(MediaAsset.created_at.desc())
            )
        ).all()
    return [to_out(a) for a in assets]


async def update_alt(
    db: Database, asset_id: uuid.UUID, user_id: uuid.UUID, alt: LocalizedText
) -> MediaOut:
    async with db.session() as session, session.begin():
        asset = await session.get(MediaAsset, asset_id)
        if asset is None:
            raise NotFound("Image")
        await require_workspace(session, asset.workspace_id, user_id, Role.EDITOR)
        asset.alt = alt.model_dump(mode="json", by_alias=True)
        return to_out(asset)


async def delete(db: Database, asset_id: uuid.UUID, user_id: uuid.UUID) -> None:
    async with db.session() as session, session.begin():
        asset = await session.get(MediaAsset, asset_id)
        if asset is None:
            raise NotFound("Image")
        await require_workspace(session, asset.workspace_id, user_id, Role.EDITOR)
        await session.delete(asset)


async def read_bytes(db: Database, asset_id: uuid.UUID, size: str) -> bytes:
    column: Any = MediaAsset.bytes_large if size == "lg" else MediaAsset.bytes_small
    async with db.session() as session:
        data: bytes | None = await session.scalar(select(column).where(MediaAsset.id == asset_id))
    if data is None:
        raise NotFound("Image")
    return data
