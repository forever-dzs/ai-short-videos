"""Project HTTP 路由。"""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_event_bus, settings_dependency
from app.api.v1.common import DeleteResult, RestoreResult
from app.core.config import Settings
from app.core.constants import ProjectStatus
from app.core.idempotency import IdempotencyService, idempotency_key_header
from app.core.pagination import Page, PageParams, page_params
from app.core.response import ApiResponse, success_response
from app.db.models.user import User
from app.db.session import get_db
from app.modules.deletions.service import ResourceDeletionService
from app.modules.projects.schemas import ProjectCreate, ProjectOut, ProjectOverview, ProjectUpdate
from app.modules.projects.service import ProjectService
from app.realtime.event_bus import RedisEventBus

router = APIRouter(prefix="/projects", tags=["Projects"])


@router.post("", response_model=ApiResponse[ProjectOut], status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreate,
    response: Response,
    idempotency_key: str = Depends(idempotency_key_header),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[ProjectOut] | JSONResponse:
    endpoint = "POST /projects"
    idempotency = IdempotencyService(session, settings)
    replay = await idempotency.begin(
        user_id=current_user.id,
        endpoint=endpoint,
        key=idempotency_key,
        request_payload=payload.model_dump(mode="json"),
    )
    if replay is not None:
        return JSONResponse(status_code=replay.status_code, content=replay.payload)
    try:
        service = ProjectService(session, settings)
        project = await service.create_in_transaction(current_user.id, payload)
        envelope = success_response(await service.get_out(project.id, current_user.id))
        payload_out = envelope.model_dump(mode="json")
        await idempotency.complete(
            user_id=current_user.id,
            endpoint=endpoint,
            key=idempotency_key,
            response_status=201,
            response_payload=payload_out,
            resource_ids={"project_id": str(project.id)},
        )
        await session.commit()
        response.status_code = 201
        return envelope
    except Exception:
        await session.rollback()
        raise


@router.get("", response_model=ApiResponse[Page[ProjectOut]])
async def list_projects(
    keyword: str | None = Query(default=None),
    project_status: ProjectStatus | None = Query(default=None, alias="status"),
    sort: Literal["created_at_desc", "updated_at_desc", "name_asc"] = Query(
        default="updated_at_desc"
    ),
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[Page[ProjectOut]]:
    items, total = await ProjectService(session, settings).list(
        current_user.id,
        keyword=keyword,
        status=project_status.value if project_status else None,
        sort=sort,
        offset=pagination.offset,
        limit=pagination.page_size,
    )
    return success_response(
        Page(
            items=items,
            total=total,
            page=pagination.page,
            page_size=pagination.page_size,
        )
    )


@router.get("/{project_id}", response_model=ApiResponse[ProjectOut])
async def get_project(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[ProjectOut]:
    return success_response(
        await ProjectService(session, settings).get_out(project_id, current_user.id)
    )


@router.get("/{project_id}/overview", response_model=ApiResponse[ProjectOverview])
async def project_overview(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[ProjectOverview]:
    return success_response(
        await ProjectService(session, settings).overview(project_id, current_user.id)
    )


@router.put("/{project_id}", response_model=ApiResponse[ProjectOut])
async def update_project(
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[ProjectOut]:
    return success_response(
        await ProjectService(session, settings).update(project_id, current_user.id, payload)
    )


@router.delete("/{project_id}", response_model=ApiResponse[DeleteResult])
async def delete_project(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
    event_bus: RedisEventBus = Depends(get_event_bus),
) -> ApiResponse[DeleteResult]:
    result = await ResourceDeletionService(session, settings, event_bus).delete_one(
        user_id=current_user.id,
        resource_type="PROJECT",
        resource_id=project_id,
    )
    return success_response(result)


@router.post("/{project_id}/restore", response_model=ApiResponse[RestoreResult])
async def restore_project(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[RestoreResult]:
    return success_response(
        await ResourceDeletionService(session, settings).restore_one(
            user_id=current_user.id,
            resource_type="PROJECT",
            resource_id=project_id,
        )
    )
