"""Concurrency check against a running API.

    uv run python scripts/concurrency.py [--base http://localhost:4005]

Creates a scratch site in the demo workspace, then:
  (a) fires 20 saves from the same base revision  -> exactly 1 succeeds, 19 get REVISION_CONFLICT
  (b) fires 20 publishes of changed content        -> exactly 1 new version is created
  (c) publishes again with no changes               -> same version id, nothing created
The scratch site is deleted afterwards. Exit code 1 if any check fails.
"""

import argparse
import asyncio
import copy
import sys
import time
from collections import Counter
from typing import Any

import httpx

PARALLEL = 20


def _hero(document: dict[str, Any]) -> dict[str, Any]:
    for section in document["sections"]:
        for block in section["blocks"]:
            if block["type"] == "hero":
                hero: dict[str, Any] = block
                return hero
    raise SystemExit("no hero block on the page")


def _report(name: str, ok: bool, detail: str) -> bool:
    print(f"{'PASS' if ok else 'FAIL'}  {name}: {detail}")
    return ok


async def main(base: str) -> int:
    async with httpx.AsyncClient(base_url=base, timeout=30) as client:
        login = await client.post(
            "/api/auth/login", json={"email": "owner@safha.demo", "password": "Demo@123"}
        )
        login.raise_for_status()
        headers = {"Authorization": f"Bearer {login.json()['accessToken']}"}
        me = (await client.get("/api/auth/me", headers=headers)).json()
        workspace_id = me["workspaces"][0]["workspaceId"]

        created = await client.post(
            f"/api/workspaces/{workspace_id}/sites",
            json={"name": f"Concurrency check {int(time.time())}", "templateId": "restaurant"},
            headers=headers,
        )
        created.raise_for_status()
        site = created.json()
        results: list[bool] = []
        try:
            page_id = site["pages"][0]["id"]
            page = (await client.get(f"/api/pages/{page_id}", headers=headers)).json()
            base_revision = page["revision"]

            async def save(i: int) -> httpx.Response:
                doc = copy.deepcopy(page["document"])
                _hero(doc)["heading"] = {"en": f"Parallel edit {i}", "ar": f"تعديل متزامن {i}"}
                return await client.put(
                    f"/api/pages/{page_id}/draft",
                    json={"baseRevision": base_revision, "document": doc},
                    headers=headers,
                )

            saves = await asyncio.gather(*(save(i) for i in range(PARALLEL)))
            codes = Counter(r.status_code for r in saves)
            conflicts = sum(
                1
                for r in saves
                if r.status_code == 409 and r.json()["error"]["code"] == "REVISION_CONFLICT"
            )
            results.append(
                _report(
                    "a) 20 parallel saves",
                    codes[200] == 1 and conflicts == PARALLEL - 1,
                    f"{codes[200]} saved, {conflicts} REVISION_CONFLICT (statuses {dict(codes)})",
                )
            )

            async def publish() -> httpx.Response:
                return await client.post(
                    f"/api/sites/{site['id']}/publish", json={}, headers=headers
                )

            publishes = await asyncio.gather(*(publish() for _ in range(PARALLEL)))
            bodies = [r.json() for r in publishes if r.status_code == 200]
            new_versions = sum(1 for b in bodies if b["created"])
            version_ids = {b["version"]["id"] for b in bodies}
            versions = (
                await client.get(f"/api/sites/{site['id']}/versions", headers=headers)
            ).json()
            results.append(
                _report(
                    "b) 20 parallel publishes",
                    len(bodies) == PARALLEL and new_versions == 1 and len(versions) == 1,
                    f"{len(bodies)} OK, {new_versions} new version, "
                    f"{len(version_ids)} distinct id, {len(versions)} version(s) stored",
                )
            )

            again = (await publish()).json()
            first_id = next(iter(version_ids)) if version_ids else None
            results.append(
                _report(
                    "c) publish with no changes",
                    again["created"] is False and again["version"]["id"] == first_id,
                    f"created={again['created']}, "
                    f"same version id={again['version']['id'] == first_id}",
                )
            )
        finally:
            await client.delete(f"/api/sites/{site['id']}", headers=headers)

    print("ALL PASS" if all(results) else "SOME CHECKS FAILED")
    return 0 if all(results) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="http://localhost:4005")
    sys.exit(asyncio.run(main(parser.parse_args().base)))
