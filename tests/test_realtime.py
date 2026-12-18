"""WebSockets through a real app instance: tickets, origin checks, presence and save events.

Starlette's TestClient runs the app (and its LISTEN connection) on its own event loop, so this
module is synchronous and creates a dedicated app.
"""

import copy
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from starlette.testclient import TestClient, WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from app.core.realtime import PresenceBoard
from app.main import create_app
from tests.conftest import make_settings
from tests.factories import PASSWORD, first_hero

ORIGIN = {"origin": "http://localhost:3005"}


@pytest.fixture(scope="module")
def tc(database_url: str) -> Iterator[TestClient]:
    with TestClient(create_app(make_settings(database_url))) as client:
        yield client


def _register(tc: TestClient, name: str) -> tuple[dict[str, str], str]:
    email = f"{uuid.uuid4().hex[:10]}@example.com"
    response = tc.post(
        "/api/auth/register", json={"email": email, "password": PASSWORD, "name": name}
    )
    assert response.status_code == 201, response.text
    tc.cookies.clear()
    return {"Authorization": f"Bearer {response.json()['accessToken']}"}, email


def _ticket(tc: TestClient, headers: dict[str, str]) -> str:
    ticket: str = tc.post("/api/ws/ticket", headers=headers).json()["ticket"]
    return ticket


def _wait_for(ws: WebSocketTestSession, kind: str, limit: int = 20) -> dict[str, Any]:
    for _ in range(limit):
        message: dict[str, Any] = ws.receive_json()
        if message["type"] == kind:
            return message
    raise AssertionError(f"no {kind} message")


def test_tickets_are_single_use_and_origin_is_checked(tc: TestClient) -> None:
    headers, _ = _register(tc, "Ticket Tester")
    ticket = _ticket(tc, headers)
    with (
        pytest.raises(WebSocketDisconnect) as bad_origin,
        tc.websocket_connect(
            f"/api/ws?ticket={ticket}", headers={"origin": "https://evil.example"}
        ),
    ):
        pass
    assert bad_origin.value.code == 4403

    with tc.websocket_connect(f"/api/ws?ticket={ticket}", headers=ORIGIN) as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello"
        assert hello["user"]["name"] == "Ticket Tester"
        ws.send_json({"type": "ping"})
        assert _wait_for(ws, "pong")["type"] == "pong"

    with (
        pytest.raises(WebSocketDisconnect) as reused,
        tc.websocket_connect(f"/api/ws?ticket={ticket}", headers=ORIGIN),
    ):
        pass
    assert reused.value.code == 4401


def test_presence_and_page_saved_reach_collaborators(tc: TestClient) -> None:
    owner, _ = _register(tc, "Aisha Owner")
    editor, editor_email = _register(tc, "Karim Editor")
    outsider, _ = _register(tc, "Olly Outsider")
    workspace_id = tc.get("/api/auth/me", headers=owner).json()["workspaces"][0]["workspaceId"]
    invite = tc.post(
        f"/api/workspaces/{workspace_id}/invites",
        json={"email": editor_email, "role": "editor"},
        headers=owner,
    ).json()
    token = invite["link"].rsplit("/", 1)[1]
    assert tc.post(f"/api/invites/{token}/accept", headers=editor).status_code == 200
    site = tc.post(
        f"/api/workspaces/{workspace_id}/sites",
        json={"name": "Velvet Rose", "templateId": "beauty_salon"},
        headers=owner,
    ).json()
    page_id = site["pages"][0]["id"]

    with (
        tc.websocket_connect(f"/api/ws?ticket={_ticket(tc, owner)}", headers=ORIGIN) as ws_owner,
        tc.websocket_connect(f"/api/ws?ticket={_ticket(tc, editor)}", headers=ORIGIN) as ws_editor,
        tc.websocket_connect(f"/api/ws?ticket={_ticket(tc, outsider)}", headers=ORIGIN) as ws_out,
    ):
        for ws in (ws_owner, ws_editor, ws_out):
            _wait_for(ws, "hello")
        ws_out.send_json({"type": "join", "siteId": site["id"], "pageId": page_id})
        assert _wait_for(ws_out, "error")["code"] == "NOT_FOUND"

        ws_owner.send_json({"type": "join", "siteId": site["id"], "pageId": page_id})
        _wait_for(ws_owner, "joined")
        ws_editor.send_json({"type": "join", "siteId": site["id"], "pageId": page_id})
        _wait_for(ws_editor, "joined")
        ws_editor.send_json(
            {"type": "presence", "siteId": site["id"], "pageId": page_id, "selection": "b_hero"}
        )
        for _ in range(10):
            presence = _wait_for(ws_owner, "presence")
            names = {u["name"]: u for u in presence["users"]}
            if names.get("Karim Editor", {}).get("selection") == "b_hero":
                break
        else:
            raise AssertionError("editor's selection never arrived")

        page = tc.get(f"/api/pages/{page_id}", headers=editor).json()
        document = copy.deepcopy(page["document"])
        first_hero(document)["heading"] = {"en": "Live edit", "ar": "تعديل مباشر"}
        saved = tc.put(
            f"/api/pages/{page_id}/draft",
            json={"baseRevision": page["revision"], "document": document, "clientId": "tab-1"},
            headers=editor,
        )
        assert saved.status_code == 200, saved.text
        event = _wait_for(ws_owner, "page.saved")
        assert event["pageId"] == page_id
        assert event["revision"] == saved.json()["revision"]
        assert event["by"]["name"] == "Karim Editor"
        assert event["clientId"] == "tab-1"
        # Big pages exceed the 8 kB NOTIFY limit: the event is slimmed and clients refetch.
        remote = (
            event.get("document")
            or tc.get(f"/api/pages/{page_id}", headers=owner).json()["document"]
        )
        assert first_hero(remote)["heading"]["en"] == "Live edit"


def test_presence_board_prunes_stale_entries() -> None:
    board = PresenceBoard(ttl=45)
    site = str(uuid.uuid4())
    first = {"connId": "c1", "userId": "u1", "name": "A"}
    assert board.upsert(site, first, now=100.0) is True
    assert board.upsert(site, first, now=101.0) is False  # heartbeat, nothing changed
    board.upsert(site, {"connId": "c2", "userId": "u2", "name": "B", "selection": "b1"}, now=140.0)
    assert [e["connId"] for e in board.list(site)] == ["c1", "c2"]
    assert board.prune(now=150.0) == {site}
    assert [e["connId"] for e in board.list(site)] == ["c2"]
    assert board.remove(site, "c2") is True
    assert board.list(site) == []
