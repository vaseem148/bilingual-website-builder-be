"""Background job handlers and periodic housekeeping (run by the in-process JobRunner)."""

from datetime import timedelta

from sqlalchemy import delete, func

from app.ai import jobs as generation
from app.ai.services import AiServices
from app.core.config import Settings
from app.core.db import Database
from app.core.jobs import ClaimedJob, JobRunner, purge_finished, requeue_expired_leases
from app.modules.auth.models import WsTicket
from app.modules.publishing import service as publishing


def register_tasks(runner: JobRunner, db: Database, settings: Settings, ai: AiServices) -> None:
    @runner.handler(generation.JOB_KIND)
    async def generate_site(job: ClaimedJob) -> None:
        await generation.run(db, ai, job.payload)

    @runner.handler(publishing.SCHEDULE_JOB)
    async def scheduled_publish(job: ClaimedJob) -> None:
        await publishing.run_scheduled(db, job.payload)

    async def requeue() -> None:
        await requeue_expired_leases(db)

    async def purge_jobs() -> None:
        await purge_finished(db, older_than=timedelta(days=2))

    async def purge_tickets() -> None:
        async with db.session() as session, session.begin():
            await session.execute(
                delete(WsTicket).where(WsTicket.expires_at < func.now() - timedelta(hours=1))
            )

    runner.every("requeue-expired-leases", 60, requeue)
    runner.every("purge-finished-jobs", 3600, purge_jobs)
    runner.every("purge-ws-tickets", 900, purge_tickets)
