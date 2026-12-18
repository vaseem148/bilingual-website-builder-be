"""WebSocket endpoint: `/api/ws?ticket=...` (ticket from `POST /api/ws/ticket`).

Client -> server:
    {"type": "join", "siteId": "...", "pageId": "..."}          enter a site's editor
    {"type": "presence", "siteId": "...", "pageId": "...", "selection": "block id"}  heartbeat
    {"type": "leave", "siteId": "..."}
    {"type": "ping"}

Server -> client: hello, joined, presence (who is here, what they selected), page.saved,
pages.changed, site.updated, site.published, generation.progress, resync, pong, error.
"""

import json
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import structlog
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core import realtime
from app.core.config import Settings
from app.core.db import Database
from app.core.errors import AppError
from app.core.realtime import Client, RealtimeHub
from app.modules.auth import service as auth_service
from app.modules.workspaces.access import require_site

router = APIRouter(tags=["realtime"])
log = structlog.get_logger("ws")

MAX_SITES_PER_SOCKET = 5
MESSAGES_PER_SECOND = 10
MAX_MESSAGE_BYTES = 4096


def origin_allowed(origin: str | None, settings: Settings) -> bool:
    """Browsers always send Origin; non-browser clients (tests, scripts) may omit it."""
    if origin is None:
        return True
    return origin.rstrip("/") in settings.allowed_origins


class RateWindow:
    def __init__(self) -> None:
        self.start = time.monotonic()
        self.count = 0

    def allow(self) -> bool:
        now = time.monotonic()
        if now - self.start >= 1:
            self.start, self.count = now, 0
        self.count += 1
        return self.count <= MESSAGES_PER_SECOND


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, ticket: str | None = None) -> None:
    app = websocket.app
    settings: Settings = app.state.settings
    db: Database = app.state.db
    hub: RealtimeHub = app.state.hub

    if not origin_allowed(websocket.headers.get("origin"), settings):
        await websocket.close(code=4403, reason="Origin not allowed")
        return
    user = await auth_service.consume_ws_ticket(db, ticket) if ticket else None
    if user is None:
        await websocket.close(code=4401, reason="Invalid or expired ticket")
        return

    await websocket.accept()
    client = hub.register(websocket, user.id, user.name, user.color)
    window = RateWindow()
    client.send(
        {
            "type": "hello",
            "connId": client.conn_id,
            "serverTime": datetime.now(UTC).isoformat(),
            "user": {"id": str(user.id), "name": user.name, "color": user.color},
        }
    )
    try:
        while True:
            raw = await websocket.receive_text()
            if not window.allow():
                client.send({"type": "error", "code": "RATE_LIMITED", "message": "Slow down"})
                continue
            message = _parse(raw)
            if message is None:
                client.send({"type": "error", "code": "BAD_MESSAGE", "message": "Invalid JSON"})
                continue
            await handle_message(message, client, hub, db)
    except WebSocketDisconnect:
        pass
    except Exception:
        log.exception("ws_error")
    finally:
        rooms = list(client.rooms)
        hub.unregister(client)
        for site_id in rooms:
            await _announce_leave(db, site_id, client)


def _parse(raw: str) -> dict[str, Any] | None:
    if len(raw) > MAX_MESSAGE_BYTES:
        return None
    try:
        value = json.loads(raw)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _uuid(value: object) -> uuid.UUID | None:
    if not isinstance(value, str):
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


def _short(value: object) -> str | None:
    return value[:64] if isinstance(value, str) and value else None


async def _announce(
    db: Database, site_id: uuid.UUID, client: Client, message: dict[str, Any]
) -> None:
    await realtime.publish_now(
        db,
        realtime.site_message(
            site_id,
            {
                "type": "presence.update",
                "connId": client.conn_id,
                "userId": str(client.user_id),
                "name": client.name,
                "color": client.color,
                "pageId": _short(message.get("pageId")),
                "selection": _short(message.get("selection")),
            },
        ),
    )


async def _announce_leave(db: Database, site_id: uuid.UUID, client: Client) -> None:
    try:
        await realtime.publish_now(
            db,
            realtime.site_message(site_id, {"type": "presence.leave", "connId": client.conn_id}),
        )
    except Exception:
        log.info("presence_leave_failed", site_id=str(site_id))


async def handle_message(
    message: dict[str, Any], client: Client, hub: RealtimeHub, db: Database
) -> None:
    kind = message.get("type")
    if kind == "ping":
        client.send({"type": "pong", "serverTime": datetime.now(UTC).isoformat()})
        return
    site_id = _uuid(message.get("siteId"))
    if kind not in ("join", "presence", "leave") or site_id is None:
        client.send({"type": "error", "code": "BAD_MESSAGE", "message": "Unknown message"})
        return
    if kind == "leave":
        hub.leave(client, site_id)
        await _announce_leave(db, site_id, client)
        return
    if kind == "join" and site_id not in client.rooms:
        if len(client.rooms) >= MAX_SITES_PER_SOCKET:
            client.send({"type": "error", "code": "TOO_MANY_SITES", "message": "Too many sites"})
            return
        try:
            async with db.session() as session:
                await require_site(session, site_id, client.user_id)
        except AppError as exc:
            client.send({"type": "error", "code": exc.code, "message": exc.message})
            return
        hub.join(client, site_id)
        client.send(
            {"type": "joined", "siteId": str(site_id), "users": hub.presence.list(str(site_id))}
        )
    if site_id not in client.rooms:
        client.send({"type": "error", "code": "NOT_JOINED", "message": "Join the site first"})
        return
    await _announce(db, site_id, client, message)
