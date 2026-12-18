import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.orm import created_at, uuid_pk


class SiteVersion(Base):
    """An immutable published snapshot: every page, the theme and SEO, frozen at publish time.

    Rows are only ever inserted. Rollback re-points `sites.live_version_id`; nothing is copied or
    rewritten, so every version stays exactly as visitors saw it.
    """

    __tablename__ = "site_versions"
    __table_args__ = (
        UniqueConstraint("site_id", "number", name="uq_site_versions_number"),
        UniqueConstraint("site_id", "content_hash", name="uq_site_versions_content_hash"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    site_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sites.id", ondelete="CASCADE"), index=True
    )
    number: Mapped[int] = mapped_column(Integer)
    content_hash: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    note: Mapped[str | None] = mapped_column(String(200))
    trigger: Mapped[str] = mapped_column(String(20), default="manual", server_default="manual")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created_at()
