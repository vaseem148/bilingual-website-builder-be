# Safha API · صفحة

The backend of **Safha**, a bilingual (English + Arabic) drag-and-drop website builder for small
businesses in the Gulf. People build a site from typed blocks, write both languages side by side,
let Claude translate with their own glossary, and publish immutable versions they can roll back.

Frontend (Next.js editor, dashboard and published sites):
**[bilingual-website-builder-fe](https://github.com/vaseem148/bilingual-website-builder-fe)**

|          |                                                                                                |
| -------- | ---------------------------------------------------------------------------------------------- |
| Stack    | Python 3.12 · FastAPI · Pydantic v2 · SQLAlchemy 2 (async) + asyncpg · Alembic · PostgreSQL 16 |
| Realtime | WebSocket rooms fed by PostgreSQL `LISTEN/NOTIFY` (works across several API instances)         |
| AI       | Anthropic Python SDK, structured outputs, server-side model fallbacks, circuit breaker         |
| Quality  | 63 pytest tests (Hypothesis property tests), 86% coverage, ruff, mypy (strict-ish), CI         |
| Runs on  | Docker (non-root), Render free plan + Neon; locally with zero setup (embedded PostgreSQL)      |

## Contents

- [Run it](#run-it) · [Architecture](#architecture) · [Data model](#data-model)
- [Autosave and conflicts](#autosave-and-conflicts) · [Publishing](#publishing)
- [The bilingual model](#the-bilingual-model) · [AI](#ai-generation-and-translation)
- [Accessibility and quality checklist](#accessibility-and-quality-checklist)
- [Realtime](#realtime) · [Media](#media) · [Security](#security)
- [Testing](#testing) · [Docker and CI](#docker-and-ci) · [Deploy](#deploy-render--neon)
- [Interview talking points](#interview-talking-points)

## Run it

Requirements: Python 3.12 and [uv](https://docs.astral.sh/uv/). No Docker or PostgreSQL install
needed: in development the API starts an embedded PostgreSQL 16 (`pgserver`) in `.pgdata/`,
migrates it and seeds demo data.

```bash
uv sync
uv run uvicorn app.main:app --port 4005
# http://localhost:4005/api/docs     interactive OpenAPI
# http://localhost:4005/api/health   status of database, realtime listener, jobs and AI
```

Demo accounts (all share the "Gulf Digital Studio" workspace), password `Demo@123`:

| Email               | Role   | Can                                                            |
| ------------------- | ------ | -------------------------------------------------------------- |
| `owner@safha.demo`  | Owner  | everything, including site address, members and deleting sites |
| `editor@safha.demo` | Editor | edit pages, translate, publish, roll back                      |
| `viewer@safha.demo` | Viewer | read sites, leads and analytics                                |

The seed creates three sites (a restaurant, a dental clinic with unpublished changes, a real-estate
agency) with 2–3 published versions each, leads and 30 days of page views.

Configuration lives in environment variables; [`.env.example`](.env.example) documents each one.
The important ones: `DATABASE_URL`, `JWT_SECRET`, `WEB_ORIGIN`, `AI_ENABLED`, `ANTHROPIC_API_KEY`.

## Architecture

```mermaid
flowchart LR
  subgraph Browser
    E[Editor / dashboard<br/>Next.js client]
    V[Visitor]
  end
  subgraph Web["Next.js (port 3005)"]
    P[/api/* rewrite proxy/]
    S[Published sites<br/>/s/slug/en·ar<br/>cached, tag revalidation]
  end
  subgraph API["FastAPI (port 4005)"]
    R[Routers<br/>auth · workspaces · sites · publishing<br/>insights · media · ai · public]
    SV[Services<br/>CAS autosave · publish lock<br/>checklist · sanitiser]
    J[Job runner<br/>scheduled publish · AI generation]
    WS[WebSocket hub<br/>rooms + presence]
    AI[Claude client<br/>structured output · fallbacks<br/>circuit breaker]
  end
  PG[(PostgreSQL 16<br/>JSONB documents<br/>LISTEN/NOTIFY)]
  C[(Claude API)]

  E -- REST --> P --> R
  E <-- ws ticket --> WS
  V --> S -- public snapshot --> R
  R --> SV --> PG
  J --> PG
  SV -- NOTIFY safha_events --> PG
  PG -- LISTEN --> WS
  J --> AI --> C
  R --> AI
```

Layout: `app/core` (config, DB, errors, security, rate limits, realtime, jobs), `app/blocks`
(the document schema, sanitiser, checklist, contrast, hashing, schema migrations),
`app/modules/<feature>` (router → service → models per feature), `app/ai` (Claude client,
translation, generation jobs), `app/templates` (six bilingual starter sites), `app/seed`.

Errors are one shape everywhere: `{"error": {"code", "message", "details"}}` with stable codes
(`REVISION_CONFLICT`, `PUBLISH_BLOCKED`, `SLUG_TAKEN`, `LAST_OWNER`, …) that the frontend
translates. JSON is camelCase on the wire (Pydantic aliases), snake_case in Python.

## Data model

```mermaid
erDiagram
  users ||--o{ memberships : has
  workspaces ||--o{ memberships : has
  workspaces ||--o{ invites : sends
  workspaces ||--o{ sites : owns
  workspaces ||--o{ media_assets : stores
  workspaces ||--o{ generations : runs
  users ||--o{ refresh_tokens : "rotating families"
  sites ||--o{ pages : contains
  pages ||--o{ page_revisions : "autosave history"
  sites ||--o{ site_versions : "immutable publishes"
  sites |o--o| site_versions : "live_version_id"
  sites ||--o{ leads : receives
  sites ||--o{ page_views : counts

  sites {
    uuid id
    text slug "unique, /s/slug"
    jsonb theme "colors, font pair, radius"
    jsonb seo "LocalizedText"
    jsonb glossary "AI translation terms"
    uuid live_version_id
    timestamptz scheduled_publish_at
  }
  pages {
    uuid id
    text slug
    int position
    jsonb document "typed blocks, schemaVersion 2"
    int revision "compare-and-swap counter"
  }
  site_versions {
    int number "unique per site"
    text content_hash "unique per site"
    jsonb snapshot "site + every page"
    text trigger "manual / scheduled / seed"
  }
  page_views {
    text page_slug
    text locale
    date day
    int views "one counter row per page, locale, day"
  }
```

A page `document` is validated by Pydantic on every write: a discriminated union of 13 block
types (hero, rich text, image, gallery, features, pricing, testimonials, FAQ, contact form, map,
call to action, opening hours, footer) inside sections. Unknown block types, duplicate ids,
`javascript:` links and future schema versions are rejected; older versions are migrated on read
(`app/blocks/migrations.py`, covered by a property test).

## Autosave and conflicts

The editor saves 900 ms after typing stops: `PUT /api/pages/{id}/draft` with the
`baseRevision` it started from.

```sql
UPDATE pages SET document = :doc, revision = revision + 1, ...
WHERE id = :id AND revision = :base_revision
RETURNING revision
```

That single statement is the whole lock. If two tabs save from the same base, PostgreSQL re-checks
the `WHERE` after waiting on the row lock, so exactly one wins; the other gets
`409 REVISION_CONFLICT` with `details.currentRevision` and who saved. No lock is held between
requests, so an idle editor never blocks anyone.

- The editor shows _Saved / Saving / Unsaved / Offline / Conflict_, retries every 4 s while offline,
  and on a conflict offers **Keep mine** (save again on `currentRevision`) or **Load theirs**.
- Every save emits `page.saved` over realtime. Other tabs with no unsaved edits reload the page;
  tabs with unsaved edits show the conflict banner immediately. The saving tab sends a `clientId`
  so it can ignore its own echo.
- Rich text is sanitised with **nh3** (Rust `ammonia`) on the server before it is stored; the
  sanitiser is idempotent (property-tested), so re-saving never changes the content.
- The last 20 revisions per page are kept (`page_revisions`) and can be restored.

## Publishing

Publishing turns every page of a site into one immutable `site_versions` row (a JSON snapshot)
and points `sites.live_version_id` at it. Published pages are served from the snapshot only, so
editing drafts never leaks to visitors, and rollback is just moving the pointer.

```mermaid
stateDiagram-v2
  [*] --> Draft: site created
  Draft --> Published: publish (checklist has no errors)
  Published --> Changes: a draft is saved
  Changes --> Published: publish / roll back
  Changes --> Changes: publish blocked (errors listed)
  Published --> Published: publish with no changes (no-op, same version)
  Draft --> Scheduled: schedule
  Changes --> Scheduled: schedule
  Scheduled --> Published: job runner at the time
  Scheduled --> Changes: blocked by the checklist (lastPublishError)
```

How concurrent publishes stay correct:

1. `SELECT ... FROM sites WHERE id = :id FOR UPDATE` serialises publishes of one site.
2. The snapshot is hashed (canonical JSON, SHA-256). If the hash equals the live version's,
   the publish is a no-op and returns the existing version (`created: false`).
3. `UNIQUE (site_id, number)` and `UNIQUE (site_id, content_hash)` back this up in the schema.
4. After commit, `site.published` goes out over realtime and the web app drops its cached copy
   (`revalidateTag`), so the next visitor gets the new version.

`scripts/concurrency.py` proves it against a running API (output from this machine):

```text
$ uv run python scripts/concurrency.py
PASS  a) 20 parallel saves: 1 saved, 19 REVISION_CONFLICT (statuses {200: 1, 409: 19})
PASS  b) 20 parallel publishes: 20 OK, 1 new version, 1 distinct id, 1 version(s) stored
PASS  c) publish with no changes: created=False, same version id=True
ALL PASS
```

Public endpoints (`/api/public/sites/{slug}`, `sitemap.xml`, `robots.txt`) send an `ETag`
derived from the version and answer `304` to revalidations. Scheduled publishing is a small job
runner in the API process that claims due sites with `FOR UPDATE SKIP LOCKED`, so running two
API instances never publishes twice.

## The bilingual model

Every piece of visible text is a `LocalizedText`:

```json
{
  "en": "Book a table",
  "ar": "احجز طاولة",
  "enStatus": "reviewed",
  "arStatus": "machine"
}
```

- Status is `missing`, `machine` (filled by AI, not yet checked by a person) or `reviewed`.
  Typing into a side marks it `reviewed`; emptying it marks it `missing`. The same rule runs in
  the API validator and the editor, so the chips never disagree.
- The editor shows both languages next to each other with a chip each, a **Translate** button per
  field, **Translate missing (n)** per block or page, and **Mark reviewed** for machine text.
- Published pages never fall back to the other language: a missing Arabic heading is a checklist
  error, not English text on an Arabic page.
- Each site has a **glossary** (`term` = always translate it this way, `keep` = write it the same
  in both languages, for brand names). Claude is told to follow it; when AI is off, fields that
  are exactly a glossary entry are still filled (as `reviewed`, since the owner wrote them).
- Arabic pages render with `dir="rtl"` and `lang="ar"`, mirrored layout (logical CSS properties)
  and an Arabic font pair; `hreflang` alternates link the two languages.

## AI: generation and translation

Two features use Claude through the official Anthropic Python SDK:

| Feature                                     | Endpoint                                         | Effort   | Output             |
| ------------------------------------------- | ------------------------------------------------ | -------- | ------------------ |
| Translate EN→AR (batch of up to 200 fields) | `POST /api/sites/{id}/translate`                 | `low`    | `TranslationBatch` |
| Generate a full site from a short brief     | `POST /api/workspaces/{id}/generate` (async job) | `medium` | `GeneratedSite`    |

```python
response = await client.beta.messages.parse(
    model=settings.anthropic_model,  # claude-opus-5-5
    max_tokens=...,
    system=SYSTEM_PROMPT,
    messages=[...],
    output_format=GeneratedSite,  # Pydantic model -> JSON schema structured output
    output_config={"effort": "medium"},
    betas=["server-side-fallback-2026-07-01"],
    fallbacks="default",  # server-side model fallback
    timeout=settings.ai_generate_timeout_seconds,
)
```

The installed SDK (anthropic 2.22) accepts both `output_config.effort` and `fallbacks="default"`;
a test runs the real client against a mocked transport and asserts the request body carries
`output_config.effort`, the JSON-schema format, `fallbacks: "default"` and the beta header.

Safety nets, because AI must never break the product:

- **Validation**: output is parsed into Pydantic models, then the same document validator,
  sanitiser and link repair as human edits run on it (a broken link becomes `/contact`).
- **Refusals / empty output / invalid output** fall back for that request.
- **Circuit breaker**: three timeouts, 5xx, 429 or connection errors in a row open it for 60 s;
  an authentication error opens it until restart. While open, calls fall back instantly.
- **Fallbacks**: generation builds the closest of six bilingual templates and returns
  `source: "template"`; translation fills glossary terms and leaves the rest `missing`, so it never
  invents text. `GET /api/ai/status` and `/api/health` report the breaker state.
- Generation runs as a job with progress events (`generation.progress`) the UI shows live.

**Enabling AI.** Set `AI_ENABLED=true` (the default) and give the SDK credentials, either:

```bash
ant auth login                 # Anthropic CLI: stores credentials the SDK picks up
# or
export ANTHROPIC_API_KEY=sk-ant-...
```

With neither, the API logs it once and every AI call uses the fallbacks above. All tests mock the
transport; nothing in this repository calls the real API.

## Accessibility and quality checklist

`GET /api/sites/{id}/checklist` runs on the draft; publishing runs it again inside the lock.
Errors block publishing, warnings are shown in the publish dialog with a "Go to block" link.

| Code                                      | Severity        | Rule                                                                        |
| ----------------------------------------- | --------------- | --------------------------------------------------------------------------- |
| `MISSING_TRANSLATION`                     | error           | One language is filled and the other is empty                               |
| `MACHINE_TRANSLATION`                     | warning         | AI text nobody has reviewed yet                                             |
| `MISSING_ALT`                             | error           | An image without alt text in a language                                     |
| `REQUIRED_FIELD`                          | error           | Empty heading, button label, image or page title                            |
| `EMPTY_PAGE` / `NO_PAGES`                 | error           | Nothing to publish                                                          |
| `BROKEN_LINK`                             | error / warning | Link to a page that does not exist (error) or a missing `#anchor` (warning) |
| `LOW_CONTRAST`                            | error / warning | Theme text or button colours under WCAG AA (below 3:1 is an error)          |
| `NO_H1` / `MULTIPLE_H1` / `HEADING_ORDER` | warning         | Heading structure for screen readers and SEO                                |
| `MISSING_SEO`                             | warning         | No search description                                                       |

Every template is tested to pass the checklist, and so is every AI-generated site.

## Realtime

- `POST /api/ws/ticket` returns a single-use, 30-second ticket (browsers cannot send an
  `Authorization` header on a WebSocket). The socket checks the `Origin` against `WEB_ORIGIN`.
- Services publish events with `NOTIFY safha_events`; each API instance `LISTEN`s and forwards
  them to its sockets. Payloads over PostgreSQL's 8 KB limit are slimmed to ids and the client
  refetches.
- Clients `join` a site room and send `presence` heartbeats (page + selected block). Everyone in
  the room sees avatars and the coloured outline of the block each person has selected.
- Events: `page.saved`, `pages.changed`, `site.updated`, `site.published`, `generation.progress`,
  `presence`, `resync` (after a reconnect the client refetches everything).

## Media

Uploads (JPEG, PNG, WebP, GIF, max 5 MB) are decoded with Pillow, EXIF-rotated, resized to 1600 px
and 640 px and stored as **WebP bytes in PostgreSQL**. That is deliberate: Render's free plan has
512 MB RAM and an ephemeral disk, so files on disk would vanish on redeploy. Images are served
with an immutable `Cache-Control` and their alt text is bilingual. Damaged files are refused with a 415.

## Security

- Argon2id passwords; 15-minute JWT access tokens; refresh tokens in an httpOnly, SameSite=Lax
  cookie, rotated on every use with reuse detection (a replayed token revokes its whole family). For
  30 seconds a used token still works, because a page that is reloaded while it loads never receives
  its new cookie.
- Roles checked per request in one place (`require_site`); the last owner cannot be removed.
- Rate limits: login, registration, uploads, AI calls and public lead submissions (with a honeypot).
- nh3 sanitising, link scheme allow-list, strict document schema, CORS limited to `WEB_ORIGIN`.
- Page views are cookie-less counters (page, language, day). No visitor data is stored.

## Testing

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy app tests scripts
uv run pytest --cov=app        # 65 tests, ~70 s, 86% coverage
uv run python scripts/concurrency.py --base http://localhost:4005
```

Each test session gets a fresh database: a throwaway embedded PostgreSQL locally, or
`TEST_DATABASE_URL` in CI. Highlights:

- `test_blocks.py`: Hypothesis round-trips of whole documents, LocalizedText invariants,
  sanitiser idempotence, schema migration, contrast reference values, every checklist rule, every
  template passes.
- `test_editor.py`: 20 parallel saves → exactly `[200] + [409] * 19`; history and restore; roles.
- `test_publishing.py`: 20 parallel publishes → one version; no-op publish; rollback with ETag/304;
  scheduled publish (including a blocked one).
- `test_ai.py`: the real SDK client against a mocked transport (request shape, 401 and 529
  breaker behaviour, refusals, glossary, generation job end to end).
- `test_realtime.py`: WebSocket origin check, single-use tickets, presence, `page.saved`.

## Docker and CI

```bash
docker build -t safha-api .
docker run -p 4005:4005 -e ENV=production -e DATABASE_URL=... -e JWT_SECRET=... safha-api
```

The image is `python:3.12-slim` with uv, installs with `uv sync --frozen --no-dev`, runs as a
non-root user and has a health check on `/api/health`. Migrations run at startup (Alembic), and
the demo seed runs only when the database is empty (`SEED_ON_EMPTY`).

`.github/workflows/ci.yml` runs ruff, format check, mypy and pytest with coverage against a
`postgres:16` service, then builds the Docker image.

Production-like boot verified locally: a `--no-dev` virtualenv (no pgserver, no test tools),
`ENV=production`, a separately started PostgreSQL in `DATABASE_URL` and a 64-character
`JWT_SECRET` → migrations applied, demo data seeded, `/api/health` returned 200.

## Deploy (Render + Neon)

[`render.yaml`](render.yaml) describes a free Render web service (Frankfurt, Docker):

1. Create a Neon project and copy the **direct** connection string (host without `-pooler`).
   LISTEN/NOTIFY needs a real session, which PgBouncer in transaction mode does not keep, so the
   pooled URL would silently break realtime.
2. New Render Blueprint from this repo. Set `DATABASE_URL` (direct Neon URL with
   `sslmode=require`) and `WEB_ORIGIN` (your web URL). `JWT_SECRET` is generated by Render.
3. Optional: `ANTHROPIC_API_KEY` to turn on AI. Without it the fallbacks keep everything working.
4. Point the web app's `API_URL` / `NEXT_PUBLIC_WS_URL` at the Render URL.

The pool is kept small (`DB_POOL_SIZE=4`) to fit Neon's free connection limit and 512 MB of RAM.

## Interview talking points

- **Optimistic concurrency without locks**: one conditional `UPDATE ... WHERE revision = :base`
  gives exactly-one-winner semantics; the 409 carries what the client needs to resolve it.
- **Publishing as immutable snapshots**: content hash for idempotence, `FOR UPDATE` for
  serialisation, unique constraints as the last line of defence; rollback is a pointer move.
- **Typed documents in JSONB**: Pydantic discriminated unions give one schema for validation,
  OpenAPI and the generated TypeScript types; versioned with migrations on read.
- **Bilingual by design**: per-language status instead of a single "translated" flag; the
  checklist refuses to publish half-translated pages; glossary for brand names.
- **AI that cannot take the product down**: structured outputs, effort per task, server-side
  fallbacks, validation, circuit breaker, deterministic template/glossary fallbacks, mocked tests.
- **Realtime that scales out**: PostgreSQL LISTEN/NOTIFY as the bus, so two API instances share
  presence and save events without Redis.
- **Fits a free tier**: images in PostgreSQL as WebP, small pool, embedded PostgreSQL for local
  development so a reviewer can run it with `uv sync && uv run uvicorn ...`.
