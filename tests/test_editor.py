"""Sites, pages and autosave: optimistic concurrency, draft history and roles."""

import asyncio
import copy
from typing import Any

import httpx

from app.core.config import Settings
from app.core.db import Database
from app.modules.workspaces.models import Role
from tests.factories import auth, first_hero, get_page, make_site, make_team, make_user


def _edited(document: dict[str, Any], heading: str) -> dict[str, Any]:
    edited = copy.deepcopy(document)
    first_hero(edited)["heading"] = {"en": heading, "ar": "عنوان جديد"}
    return edited


async def _save(
    client: httpx.AsyncClient, headers: dict[str, str], page_id: str, base: int, doc: dict[str, Any]
) -> httpx.Response:
    return await client.put(
        f"/api/pages/{page_id}/draft",
        json={"baseRevision": base, "document": doc, "clientId": "test"},
        headers=headers,
    )


async def test_create_site_from_template(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    workspace_id, (owner,) = await make_team(db, settings, Role.OWNER)
    site = await make_site(client, owner.headers, workspace_id, "dental", "Marina Smiles")
    assert site["slug"] == "marina-smiles"
    assert site["status"] == "draft"
    assert site["role"] == "owner"
    assert [p["slug"] for p in site["pages"]] == ["home", "treatments", "contact"]
    # A second site with the same name gets a unique slug.
    again = await make_site(client, owner.headers, workspace_id, None, "Marina Smiles")
    assert again["slug"] != site["slug"]
    assert [p["slug"] for p in again["pages"]] == ["home"]

    listed = await client.get(f"/api/workspaces/{workspace_id}/sites", headers=owner.headers)
    assert {s["slug"] for s in listed.json()} == {site["slug"], again["slug"]}


async def test_autosave_and_stale_save_conflict(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    workspace_id, (owner, editor) = await make_team(db, settings, Role.OWNER, Role.EDITOR)
    site = await make_site(client, owner.headers, workspace_id)
    page = await get_page(client, editor.headers, site["pages"][0]["id"])
    base = page["revision"]

    saved = await _save(client, editor.headers, page["id"], base, _edited(page["document"], "A"))
    assert saved.status_code == 200, saved.text
    assert saved.json()["revision"] == base + 1

    stale = await _save(client, owner.headers, page["id"], base, _edited(page["document"], "B"))
    assert stale.status_code == 409
    error = stale.json()["error"]
    assert error["code"] == "REVISION_CONFLICT"
    assert error["details"]["currentRevision"] == base + 1
    assert error["details"]["updatedBy"] == "Editor User"

    reloaded = await get_page(client, owner.headers, page["id"])
    assert first_hero(reloaded["document"])["heading"]["en"] == "A"
    assert reloaded["updatedBy"]["name"] == "Editor User"


async def test_twenty_parallel_saves_from_one_revision_exactly_one_wins(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    workspace_id, (owner,) = await make_team(db, settings, Role.OWNER)
    site = await make_site(client, owner.headers, workspace_id)
    page = await get_page(client, owner.headers, site["pages"][0]["id"])
    base = page["revision"]

    responses = await asyncio.gather(
        *(
            _save(client, owner.headers, page["id"], base, _edited(page["document"], f"Edit {i}"))
            for i in range(20)
        )
    )
    codes = sorted(r.status_code for r in responses)
    assert codes == [200] + [409] * 19
    conflicts = [r.json()["error"] for r in responses if r.status_code == 409]
    assert {e["code"] for e in conflicts} == {"REVISION_CONFLICT"}
    assert {e["details"]["currentRevision"] for e in conflicts} == {base + 1}

    winner = next(r for r in responses if r.status_code == 200)
    final = await get_page(client, owner.headers, page["id"])
    assert final["revision"] == winner.json()["revision"] == base + 1


async def test_invalid_documents_are_rejected(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    workspace_id, (owner,) = await make_team(db, settings, Role.OWNER)
    site = await make_site(client, owner.headers, workspace_id)
    page = await get_page(client, owner.headers, site["pages"][0]["id"])
    doc = copy.deepcopy(page["document"])
    first_hero(doc)["ctaHref"] = "javascript:alert(1)"
    bad = await _save(client, owner.headers, page["id"], page["revision"], doc)
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "VALIDATION_ERROR"

    doc = copy.deepcopy(page["document"])
    doc["sections"][0]["blocks"][0]["subheading"] = {
        "en": "<script>alert(1)</script>",
        "ar": "",
    }
    # Plain-text fields keep text as text; the renderer escapes it. Rich text is sanitised.
    rich = copy.deepcopy(page["document"])
    rich["sections"].append(
        {
            "id": "s_rich0001",
            "blocks": [
                {
                    "id": "b_rich0001",
                    "type": "rich_text",
                    "body": {
                        "en": "<p onclick='x()'>Hi<script>bad()</script></p>",
                        "ar": "<p>أهلا</p>",
                    },
                }
            ],
        }
    )
    ok = await _save(client, owner.headers, page["id"], page["revision"], rich)
    assert ok.status_code == 200, ok.text
    stored = await get_page(client, owner.headers, page["id"])
    body = stored["document"]["sections"][-1]["blocks"][0]["body"]
    assert body["en"] == "<p>Hi</p>"


async def test_history_is_pruned_and_restorable(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    workspace_id, (owner,) = await make_team(db, settings, Role.OWNER)
    site = await make_site(client, owner.headers, workspace_id)
    page = await get_page(client, owner.headers, site["pages"][0]["id"])
    revision = page["revision"]
    for i in range(settings.draft_history_limit + 3):
        saved = await _save(
            client, owner.headers, page["id"], revision, _edited(page["document"], f"Save {i}")
        )
        assert saved.status_code == 200, saved.text
        revision = saved.json()["revision"]

    history = (await client.get(f"/api/pages/{page['id']}/history", headers=owner.headers)).json()
    assert len(history) == settings.draft_history_limit
    assert history[0]["revision"] == revision
    oldest = history[-1]["revision"]
    detail = await client.get(f"/api/pages/{page['id']}/history/{oldest}", headers=owner.headers)
    expected = first_hero(detail.json()["document"])["heading"]["en"]

    restored = await client.post(
        f"/api/pages/{page['id']}/history/{oldest}/restore",
        json={"baseRevision": revision},
        headers=owner.headers,
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["revision"] == revision + 1
    current = await get_page(client, owner.headers, page["id"])
    assert first_hero(current["document"])["heading"]["en"] == expected

    # The restore itself pushed `oldest` out of the history window; restore a newer one instead.
    stale = await client.post(
        f"/api/pages/{page['id']}/history/{history[1]['revision']}/restore",
        json={"baseRevision": revision},
        headers=owner.headers,
    )
    assert stale.status_code == 409


async def test_pages_create_duplicate_reorder_delete(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    workspace_id, (owner,) = await make_team(db, settings, Role.OWNER)
    site = await make_site(client, owner.headers, workspace_id)
    home = site["pages"][0]
    created = await client.post(
        f"/api/sites/{site['id']}/pages",
        json={"slug": "offers", "title": {"en": "Offers", "ar": "العروض"}, "copyFrom": home["id"]},
        headers=owner.headers,
    )
    assert created.status_code == 201, created.text
    copy_doc = created.json()["document"]
    assert copy_doc["title"]["en"] == "Offers"
    assert len(copy_doc["sections"]) > 0

    duplicate = await client.post(
        f"/api/sites/{site['id']}/pages",
        json={"slug": "offers", "title": {"en": "Again", "ar": "مرة"}},
        headers=owner.headers,
    )
    assert duplicate.status_code == 409

    ids = [p["id"] for p in site["pages"]] + [created.json()["id"]]
    order = [ids[-1], *ids[:-1]]
    reordered = await client.put(
        f"/api/sites/{site['id']}/pages/order", json={"pageIds": order}, headers=owner.headers
    )
    assert reordered.status_code == 200, reordered.text
    fresh = (await client.get(f"/api/sites/{site['id']}", headers=owner.headers)).json()
    assert [p["id"] for p in fresh["pages"]] == order

    deleted = await client.delete(f"/api/pages/{created.json()['id']}", headers=owner.headers)
    assert deleted.status_code == 200


async def test_roles_are_enforced(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    workspace_id, (owner, editor, viewer) = await make_team(
        db, settings, Role.OWNER, Role.EDITOR, Role.VIEWER
    )
    outsider = auth(await make_user(db, settings, "Outsider"), settings)
    site = await make_site(client, owner.headers, workspace_id)
    page = await get_page(client, viewer.headers, site["pages"][0]["id"])

    viewer_save = await _save(
        client, viewer.headers, page["id"], page["revision"], page["document"]
    )
    assert viewer_save.status_code == 403
    outsider_read = await client.get(f"/api/pages/{page['id']}", headers=outsider)
    assert outsider_read.status_code == 404
    viewer_create = await client.post(
        f"/api/workspaces/{workspace_id}/sites", json={"name": "Nope"}, headers=viewer.headers
    )
    assert viewer_create.status_code == 403

    # Editors edit content; renaming the slug and deleting the site are owner-only.
    rename = await client.patch(
        f"/api/sites/{site['id']}", json={"slug": "new-slug"}, headers=editor.headers
    )
    assert rename.status_code == 403
    theme = await client.patch(
        f"/api/sites/{site['id']}",
        json={"theme": {**site["theme"], "primary": "#1d4ed8"}},
        headers=editor.headers,
    )
    assert theme.status_code == 200, theme.text
    assert theme.json()["theme"]["primary"] == "#1d4ed8"
    assert (
        await client.delete(f"/api/sites/{site['id']}", headers=editor.headers)
    ).status_code == 403
    assert (
        await client.delete(f"/api/sites/{site['id']}", headers=owner.headers)
    ).status_code == 200
