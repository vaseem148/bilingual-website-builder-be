"""Accounts, sessions, workspaces, invites and roles."""

import httpx

from app.core.config import Settings
from app.core.db import Database
from app.modules.workspaces.models import Role
from tests.factories import PASSWORD, auth, make_team, make_user


async def test_register_login_refresh_logout(client: httpx.AsyncClient) -> None:
    registered = await client.post(
        "/api/auth/register",
        json={"email": "Layla@Example.com", "password": PASSWORD, "name": "Layla Hassan"},
    )
    assert registered.status_code == 201, registered.text
    token = registered.json()["accessToken"]
    assert "sf_refresh" in registered.cookies

    me = (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})).json()
    assert me["email"] == "layla@example.com"
    assert [w["role"] for w in me["workspaces"]] == ["owner"]
    assert me["workspaces"][0]["workspaceName"] == "Layla Hassan's workspace"

    duplicate = await client.post(
        "/api/auth/register",
        json={"email": "layla@example.com", "password": PASSWORD, "name": "Someone"},
    )
    assert duplicate.status_code == 409

    wrong = await client.post(
        "/api/auth/login", json={"email": "layla@example.com", "password": "nope-nope"}
    )
    assert wrong.status_code == 401
    login = await client.post(
        "/api/auth/login", json={"email": "LAYLA@example.com", "password": PASSWORD}
    )
    assert login.status_code == 200

    refreshed = await client.post("/api/auth/refresh")
    assert refreshed.status_code == 200, refreshed.text
    assert (await client.post("/api/auth/logout")).status_code == 200
    client.cookies.clear()
    assert (await client.post("/api/auth/refresh")).status_code == 401


async def test_requests_without_a_token_are_rejected(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/workspaces")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"
    bad = await client.get("/api/workspaces", headers={"Authorization": "Bearer nonsense"})
    assert bad.status_code == 401


async def test_invite_accept_and_role_changes(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    workspace_id, (owner, editor) = await make_team(db, settings, Role.OWNER, Role.EDITOR)
    newcomer = await make_user(db, settings, "Newcomer")
    stranger = await make_user(db, settings, "Stranger")
    base = f"/api/workspaces/{workspace_id}"

    denied = await client.post(
        f"{base}/invites", json={"email": newcomer.email, "role": "viewer"}, headers=editor.headers
    )
    assert denied.status_code == 403
    invite = await client.post(
        f"{base}/invites", json={"email": newcomer.email, "role": "viewer"}, headers=owner.headers
    )
    assert invite.status_code == 201, invite.text
    link = invite.json()["link"]
    assert link.startswith("/en/invite/")  # relative: the web app owns the host
    token = link.rsplit("/", 1)[1]

    info = (await client.get(f"/api/invites/{token}")).json()
    assert (info["workspaceName"], info["role"], info["status"]) == (
        "Test workspace",
        "viewer",
        "pending",
    )
    wrong_person = await client.post(
        f"/api/invites/{token}/accept", headers=auth(stranger, settings)
    )
    assert wrong_person.status_code == 403
    accepted = await client.post(f"/api/invites/{token}/accept", headers=auth(newcomer, settings))
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["role"] == "viewer"
    reused = await client.post(f"/api/invites/{token}/accept", headers=auth(newcomer, settings))
    assert reused.status_code == 410

    members = (await client.get(f"{base}/members", headers=owner.headers)).json()["members"]
    assert {m["name"]: m["role"] for m in members} == {
        "Owner User": "owner",
        "Editor User": "editor",
        "Newcomer": "viewer",
    }

    promote = await client.patch(
        f"{base}/members/{newcomer.id}", json={"role": "editor"}, headers=owner.headers
    )
    assert promote.status_code == 200
    last_owner = await client.patch(
        f"{base}/members/{owner.user.id}", json={"role": "editor"}, headers=owner.headers
    )
    assert last_owner.status_code == 409
    assert last_owner.json()["error"]["code"] == "LAST_OWNER"
    removed = await client.delete(f"{base}/members/{editor.user.id}", headers=owner.headers)
    assert removed.status_code == 200
    gone = await client.get(f"{base}/sites", headers=editor.headers)
    assert gone.status_code == 404


async def test_ws_tickets_are_issued_to_signed_in_users(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    _, (owner,) = await make_team(db, settings, Role.OWNER)
    ticket = await client.post("/api/ws/ticket", headers=owner.headers)
    assert ticket.status_code == 200
    assert len(ticket.json()["ticket"]) >= 32
    assert ticket.json()["path"] == "/api/ws"
