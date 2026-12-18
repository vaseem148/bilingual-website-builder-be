"""Realtime fan-out over Postgres LISTEN/NOTIFY, plus editor presence.

Publishing: services call `publish(session, message)` *inside* their transaction. NOTIFY is
transactional: listeners receive it only if the transaction commits, and in commit order, so a
"page saved" event can never announce a save that was rolled back.

Fan-out: every API instance holds one LISTEN connection and forwards each message to the WebSocket
clients connected to *that* instance, so several instances stay in sync with no broker to run.
Each client has a bounded send queue drained by its own task; one slow client can't stall the rest.

Presence ("who is in the editor and what they selected") travels the same way. Every instance keeps
a replicated board built from `presence.update` / `presence.leave` events. Clients heartbeat every
~20 s and entries expire after PRESENCE_TTL_SECONDS, which also cleans up after a crashed instance.
"""

import asyncio
import contextlib
import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import asyncpg
import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocket, WebSocketState

from app.core import metrics
from app.core.db import Database

log = structlog.get_logger("realtime")

CHANNEL = "safha_events"
CLIENT_QUEUE_SIZE = 256
NOTIFY_PAYLOAD_LIMIT = 7900  # Postgres caps NOTIFY payloads at 8000 bytes
PRESENCE_TTL_SECONDS = 45.0
# What survives when an event is too large for NOTIFY: enough for clients to refetch.
_SLIM_KEYS = ("type", "pageId", "revision", "by", "clientId", "versionId", "number")


def utcnow_iso() -> str:
    return datetime.now(UTC).isoformat()


def dumps(message: dict[str, Any]) -> str:
    return json.dumps(message, separators=(",", ":"), default=str, ensure_ascii=False)


async def publish(session: AsyncSession, message: dict[str, Any]) -> None:
    """Queue a NOTIFY in the current transaction (delivered on commit)."""
    payload = dumps(message)
    if len(payload.encode()) > NOTIFY_PAYLOAD_LIMIT:
        # Too big for NOTIFY: subscribers refetch instead.
        event = message.get("event") or {}
        payload = dumps(
            {
                **{k: v for k, v in message.items() if k != "event"},
                "event": {k: v for k, v in event.items() if k in _SLIM_KEYS},
            }
        )
    await session.execute(
        text("SELECT pg_notify(:channel, :payload)"), {"channel": CHANNEL, "payload": payload}
    )


async def publish_now(db: Database, message: dict[str, Any]) -> None:
    """NOTIFY outside any business transaction (presence heartbeats)."""
    async with db.session() as session, session.begin():
        await publish(session, message)


def site_message(site_id: uuid.UUID, event: dict[str, Any]) -> dict[str, Any]:
    return {"scope": "site", "siteId": str(site_id), "event": event}


def user_message(user_id: uuid.UUID, event: dict[str, Any]) -> dict[str, Any]:
    return {"scope": "user", "userId": str(user_id), "event": event}


@dataclass(eq=False)
class Client:
    websocket: WebSocket
    user_id: uuid.UUID
    name: str
    color: str
    conn_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    queue: asyncio.Queue[str] = field(default_factory=lambda: asyncio.Queue(CLIENT_QUEUE_SIZE))
    rooms: set[uuid.UUID] = field(default_factory=set)
    sender: asyncio.Task[None] | None = None
    closed: bool = False

    def send(self, message: dict[str, Any]) -> bool:
        if self.closed:
            return False
        try:
            self.queue.put_nowait(dumps(message))
            return True
        except asyncio.QueueFull:
            self.closed = True
            log.warning("ws_slow_consumer_dropped", user_id=str(self.user_id))
            asyncio.get_running_loop().create_task(self.close(4008))
            return False

    async def close(self, code: int) -> None:
        with contextlib.suppress(Exception):
            if self.websocket.application_state == WebSocketState.CONNECTED:
                await self.websocket.close(code=code)

    async def run_sender(self) -> None:
        try:
            while True:
                text_ = await self.queue.get()
                await self.websocket.send_text(text_)
        except asyncio.CancelledError:
            raise
        except Exception:
            self.closed = True


@dataclass
class PresenceEntry:
    conn_id: str
    user_id: str
    name: str
    color: str
    page_id: str | None
    selection: str | None
    expires_at: float

    def public(self) -> dict[str, Any]:
        return {
            "connId": self.conn_id,
            "userId": self.user_id,
            "name": self.name,
            "color": self.color,
            "pageId": self.page_id,
            "selection": self.selection,
        }


class PresenceBoard:
    """site id -> connection id -> entry. Pure data structure, easy to test."""

    def __init__(self, ttl: float = PRESENCE_TTL_SECONDS) -> None:
        self.ttl = ttl
        self.sites: dict[str, dict[str, PresenceEntry]] = {}

    def upsert(self, site_id: str, data: dict[str, Any], now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        entry = PresenceEntry(
            conn_id=str(data["connId"]),
            user_id=str(data["userId"]),
            name=str(data.get("name", "")),
            color=str(data.get("color", "#6366f1")),
            page_id=data.get("pageId"),
            selection=data.get("selection"),
            expires_at=now + self.ttl,
        )
        board = self.sites.setdefault(site_id, {})
        previous = board.get(entry.conn_id)
        board[entry.conn_id] = entry
        return previous is None or previous.public() != entry.public()

    def remove(self, site_id: str, conn_id: str) -> bool:
        board = self.sites.get(site_id)
        if not board or conn_id not in board:
            return False
        del board[conn_id]
        if not board:
            del self.sites[site_id]
        return True

    def prune(self, now: float | None = None) -> set[str]:
        now = time.monotonic() if now is None else now
        changed: set[str] = set()
        for site_id, board in list(self.sites.items()):
            for conn_id, entry in list(board.items()):
                if entry.expires_at <= now:
                    del board[conn_id]
                    changed.add(site_id)
            if not board:
                del self.sites[site_id]
        return changed

    def list(self, site_id: str) -> list[dict[str, Any]]:
        entries = self.sites.get(site_id, {}).values()
        return [e.public() for e in sorted(entries, key=lambda e: (e.name, e.conn_id))]


class RealtimeHub:
    def __init__(self, dsn: str, *, keepalive_seconds: float = 20.0) -> None:
        self.dsn = dsn
        self.keepalive_seconds = keepalive_seconds
        self.rooms: dict[uuid.UUID, set[Client]] = {}
        self.users: dict[uuid.UUID, set[Client]] = {}
        self.clients: set[Client] = set()
        self.presence = PresenceBoard()
        self._tasks: list[asyncio.Task[None]] = []
        self._connected = asyncio.Event()
        self._stopping = False

    # -- lifecycle -------------------------------------------------------------------------------

    async def start(self) -> None:
        self._stopping = False
        self._tasks = [
            asyncio.create_task(self._listen_forever(), name="realtime-listener"),
            asyncio.create_task(self._prune_forever(), name="presence-pruner"),
        ]
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._connected.wait(), timeout=10)

    async def stop(self) -> None:
        self._stopping = True
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._tasks.clear()
        for client in list(self.clients):
            await client.close(1001)
            self.unregister(client)

    @property
    def listening(self) -> bool:
        return self._connected.is_set()

    async def _listen_forever(self) -> None:
        delay = 0.5
        first = True
        while not self._stopping:
            conn: asyncpg.Connection | None = None
            try:
                conn = await asyncpg.connect(self.dsn)
                await conn.add_listener(CHANNEL, self._on_notify)
                self._connected.set()
                delay = 0.5
                log.info("realtime_listening", channel=CHANNEL)
                if not first:
                    # Events may have been missed while disconnected: everyone refetches.
                    self.broadcast_all({"type": "resync", "serverTime": utcnow_iso()})
                first = False
                while not self._stopping:
                    await asyncio.sleep(self.keepalive_seconds)
                    await conn.fetchval("SELECT 1")
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._connected.clear()
                log.warning("realtime_listener_lost", error=str(exc), retry_in=delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 15.0)
            finally:
                if conn is not None:
                    with contextlib.suppress(Exception):
                        await conn.close(timeout=2)

    async def _prune_forever(self) -> None:
        while not self._stopping:
            await asyncio.sleep(10)
            for site_id in self.presence.prune():
                self._send_presence(uuid.UUID(site_id))

    # -- registry --------------------------------------------------------------------------------

    def register(self, websocket: WebSocket, user_id: uuid.UUID, name: str, color: str) -> Client:
        client = Client(websocket=websocket, user_id=user_id, name=name, color=color)
        client.sender = asyncio.create_task(client.run_sender())
        self.clients.add(client)
        self.users.setdefault(user_id, set()).add(client)
        metrics.WS_CONNECTIONS.inc()
        return client

    def unregister(self, client: Client) -> None:
        if client not in self.clients:
            return
        self.clients.discard(client)
        client.closed = True
        for room in list(client.rooms):
            self.leave(client, room)
        if client.user_id in self.users:
            self.users[client.user_id].discard(client)
            if not self.users[client.user_id]:
                del self.users[client.user_id]
        if client.sender:
            client.sender.cancel()
        metrics.WS_CONNECTIONS.dec()

    def join(self, client: Client, site_id: uuid.UUID) -> None:
        client.rooms.add(site_id)
        self.rooms.setdefault(site_id, set()).add(client)

    def leave(self, client: Client, site_id: uuid.UUID) -> None:
        client.rooms.discard(site_id)
        members = self.rooms.get(site_id)
        if members is not None:
            members.discard(client)
            if not members:
                del self.rooms[site_id]

    # -- dispatch --------------------------------------------------------------------------------

    def _on_notify(self, _conn: object, _pid: int, _channel: str, payload: object) -> None:
        try:
            message = json.loads(str(payload))
        except ValueError:
            log.warning("realtime_bad_payload")
            return
        self.dispatch(message)

    def dispatch(self, message: dict[str, Any]) -> None:
        event = message.get("event") or {}
        scope = message.get("scope")
        kind = str(event.get("type", "unknown"))
        metrics.WS_EVENTS.labels(kind).inc()
        if scope == "site":
            site_id = uuid.UUID(message["siteId"])
            if kind == "presence.update":
                if self.presence.upsert(str(site_id), event):
                    self._send_presence(site_id)
                return
            if kind == "presence.leave":
                if self.presence.remove(str(site_id), str(event.get("connId"))):
                    self._send_presence(site_id)
                return
            for client in list(self.rooms.get(site_id, ())):
                client.send({**event, "siteId": str(site_id)})
        elif scope == "user":
            user_id = uuid.UUID(message["userId"])
            for client in list(self.users.get(user_id, ())):
                client.send(event)

    def _send_presence(self, site_id: uuid.UUID) -> None:
        users = self.presence.list(str(site_id))
        for client in list(self.rooms.get(site_id, ())):
            client.send({"type": "presence", "siteId": str(site_id), "users": users})

    def broadcast_all(self, event: dict[str, Any]) -> None:
        for client in list(self.clients):
            client.send(event)
