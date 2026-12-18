import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Integer, LargeBinary, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.orm import created_at, uuid_pk


class MediaAsset(Base):
    """A media-library image.

    Uploads are re-encoded to WebP at two widths and kept in Postgres (bytea): Render's disk is
    ephemeral and every API instance must serve the same bytes. Library entries can also point at
    an external URL (`source_url`, used by the seeded Unsplash photos) and then hold no bytes.
    """

    __tablename__ = "media_assets"

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    filename: Mapped[str] = mapped_column(String(200))
    source_url: Mapped[str | None] = mapped_column(String(1000))
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    bytes_large: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    bytes_small: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    size_large: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    alt: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[datetime] = created_at()
