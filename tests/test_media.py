"""Media library: uploads are validated, re-encoded to WebP at two widths and served immutable."""

import io

import httpx
from PIL import Image

from app.core.config import Settings
from app.core.db import Database
from app.modules.workspaces.models import Role
from tests.factories import make_team


def _png(width: int, height: int) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (15, 118, 110)).save(buffer, "PNG")
    return buffer.getvalue()


async def test_upload_resize_serve_and_delete(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    workspace_id, (owner, viewer) = await make_team(db, settings, Role.OWNER, Role.VIEWER)
    url = f"/api/workspaces/{workspace_id}/media"
    files = {"file": ("terrace.png", _png(2400, 1200), "image/png")}

    denied = await client.post(url, files=files, headers=viewer.headers)
    assert denied.status_code == 403
    uploaded = await client.post(url, files=files, headers=owner.headers)
    assert uploaded.status_code == 201, uploaded.text
    asset = uploaded.json()
    assert (asset["width"], asset["height"]) == (1600, 800)
    assert asset["url"] == f"/api/media/{asset['id']}/lg.webp"
    assert asset["external"] is False

    large = await client.get(asset["url"])
    assert large.status_code == 200
    assert large.headers["content-type"] == "image/webp"
    assert "immutable" in large.headers["cache-control"]
    small = await client.get(asset["smallUrl"])
    with Image.open(io.BytesIO(small.content)) as image:
        assert (image.format, image.size) == ("WEBP", (640, 320))

    alt = await client.patch(
        f"/api/media/{asset['id']}",
        json={"en": "Terrace at sunset", "ar": "الشرفة عند الغروب"},
        headers=owner.headers,
    )
    assert alt.json()["alt"]["ar"] == "الشرفة عند الغروب"
    listed = (await client.get(url, headers=viewer.headers)).json()
    assert [m["id"] for m in listed] == [asset["id"]]

    assert (
        await client.delete(f"/api/media/{asset['id']}", headers=owner.headers)
    ).status_code == 200
    assert (await client.get(asset["url"])).status_code == 404


async def test_rejects_non_images_and_large_files(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    workspace_id, (owner,) = await make_team(db, settings, Role.OWNER)
    url = f"/api/workspaces/{workspace_id}/media"
    fake = await client.post(
        url,
        files={"file": ("cat.png", b"<svg onload=alert(1)>", "image/png")},
        headers=owner.headers,
    )
    assert fake.status_code == 415
    assert fake.json()["error"]["code"] == "UNSUPPORTED_FILE"
    huge = await client.post(
        url,
        files={"file": ("big.png", b"0" * (settings.media_max_bytes + 10), "image/png")},
        headers=owner.headers,
    )
    assert huge.status_code == 413
