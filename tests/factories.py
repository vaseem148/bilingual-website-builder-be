"""Helpers that create users, workspaces and sites directly or through the API."""

import uuid
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import Settings
from app.core.db import Database
from app.core.security import create_access_token, hash_password
from app.modules.auth.models import User
from app.modules.workspaces.models import Membership, Role, Workspace

PASSWORD = "Passw0rd!"


@dataclass(frozen=True)
class Member:
    user: User
    headers: dict[str, str]


async def make_user(db: Database, settings: Settings, name: str = "Test User") -> User:
    async with db.session() as session, session.begin():
        user = User(
            email=f"{uuid.uuid4().hex[:10]}@example.com",
            name=name,
            password_hash=hash_password(PASSWORD, settings),
        )
        session.add(user)
    return user


def auth(user: User, settings: Settings) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id, 'user', settings)}"}


async def make_team(
    db: Database, settings: Settings, *roles: Role
) -> tuple[uuid.UUID, list[Member]]:
    """A workspace with one member per role given (in that order)."""
    members: list[Member] = []
    async with db.session() as session, session.begin():
        workspace = Workspace(name="Test workspace")
        session.add(workspace)
        await session.flush()
        workspace_id = workspace.id
    for role in roles:
        user = await make_user(db, settings, name=f"{role.value.title()} User")
        async with db.session() as session, session.begin():
            session.add(Membership(workspace_id=workspace_id, user_id=user.id, role=role))
        members.append(Member(user=user, headers=auth(user, settings)))
    return workspace_id, members


async def make_site(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    workspace_id: uuid.UUID,
    template: str | None = "restaurant",
    name: str = "Saffron Table",
) -> dict[str, Any]:
    body: dict[str, Any] = {"name": name}
    if template:
        body["templateId"] = template
    response = await client.post(
        f"/api/workspaces/{workspace_id}/sites", json=body, headers=headers
    )
    assert response.status_code == 201, response.text
    site: dict[str, Any] = response.json()
    return site


async def get_page(
    client: httpx.AsyncClient, headers: dict[str, str], page_id: str
) -> dict[str, Any]:
    response = await client.get(f"/api/pages/{page_id}", headers=headers)
    assert response.status_code == 200, response.text
    page: dict[str, Any] = response.json()
    return page


def first_hero(document: dict[str, Any]) -> dict[str, Any]:
    for section in document["sections"]:
        for block in section["blocks"]:
            if block["type"] == "hero":
                hero: dict[str, Any] = block
                return hero
    raise AssertionError("no hero block")
