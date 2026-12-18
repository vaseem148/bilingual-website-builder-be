import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.ai import jobs
from app.ai.schemas import (
    AiStatus,
    GenerateIn,
    GenerationOut,
    TemplateOut,
    TranslateIn,
    TranslateItemOut,
    TranslateOut,
)
from app.ai.services import AiServices
from app.ai.translate import SourceItem
from app.blocks.schema import Glossary
from app.core.schemas import ERROR_RESPONSES
from app.modules.auth.deps import AuthUser, DbDep, LimiterDep
from app.modules.workspaces.access import require_site
from app.modules.workspaces.models import Role
from app.templates.library import TEMPLATES

router = APIRouter(tags=["ai"], responses=ERROR_RESPONSES)


def get_ai(request: Request) -> AiServices:
    ai: AiServices = request.app.state.ai
    return ai


AiDep = Annotated[AiServices, Depends(get_ai)]


@router.get("/ai/status", response_model=AiStatus)
async def status(ai: AiDep) -> AiStatus:
    """Whether Claude is configured and the circuit breaker is closed."""
    return AiStatus.model_validate(ai.claude.status)


@router.get("/templates", response_model=list[TemplateOut])
async def templates() -> list[TemplateOut]:
    out = []
    for info in TEMPLATES.values():
        built = info.build(info.sample)
        out.append(
            TemplateOut(
                id=info.id,
                name=info.name,
                description=info.description,
                preview_image=info.preview_image,
                page_count=len(built.pages),
                primary_color=built.theme.primary,
                sample_name=info.sample.name_en,
            )
        )
    return out


@router.post("/sites/{site_id}/translate", response_model=TranslateOut)
async def translate(
    site_id: uuid.UUID,
    data: TranslateIn,
    user: AuthUser,
    db: DbDep,
    ai: AiDep,
    limiter: LimiterDep,
) -> TranslateOut:
    """Translate fields EN<->AR using the site's glossary. Results are `machine` until reviewed;
    without Claude only glossary hits are filled and the rest come back `missing`."""
    limiter.hit(f"translate:{user.id}", capacity=30, per_seconds=60)
    async with db.session() as session:
        site, _ = await require_site(session, site_id, user.id, Role.EDITOR)
        glossary = Glossary.model_validate(site.glossary or {}).entries
    result = await ai.translator.translate(
        [SourceItem(i.key, i.text, i.html) for i in data.items], data.direction, glossary
    )
    return TranslateOut(
        items=[TranslateItemOut(key=i.key, text=i.text, status=i.status) for i in result.items],
        source=result.source,
        glossary_hits=result.glossary_hits,
    )


@router.post("/workspaces/{workspace_id}/generate", response_model=GenerationOut, status_code=202)
async def generate(
    workspace_id: uuid.UUID,
    data: GenerateIn,
    request: Request,
    user: AuthUser,
    db: DbDep,
    limiter: LimiterDep,
) -> GenerationOut:
    """Start generating a site in the background. Progress arrives as `generation.progress`
    WebSocket events; poll `GET /generations/{id}` as a fallback."""
    limiter.hit(f"generate:{user.id}", capacity=5, per_seconds=300)
    out = await jobs.start(db, workspace_id, user, data)
    runner = request.app.state.runner
    if runner is not None:
        runner.wake()
    return out


@router.get("/generations/{generation_id}", response_model=GenerationOut)
async def generation(generation_id: uuid.UUID, user: AuthUser, db: DbDep) -> GenerationOut:
    return await jobs.get(db, generation_id, user.id)
