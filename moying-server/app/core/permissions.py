"""统一资源归属校验入口。"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ResourceNotFound
from app.db.models.job import Job
from app.db.models.project import Project


async def get_owned_project_or_404(
    session: AsyncSession,
    user_id,
    project_id,
) -> Project:
    stmt = select(Project).where(
        Project.id == project_id,
        Project.user_id == user_id,
        Project.deleted_at.is_(None),
    )
    project = await session.scalar(stmt)
    if project is None:
        raise ResourceNotFound("项目不存在")
    return project


async def get_owned_job_or_404(
    session: AsyncSession,
    user_id,
    job_id,
) -> Job:
    job = await session.scalar(select(Job).where(Job.id == job_id, Job.user_id == user_id))
    if job is None:
        raise ResourceNotFound("任务不存在")
    return job
