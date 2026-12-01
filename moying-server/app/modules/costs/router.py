"""成本明细与汇总路由。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.pagination import Page, PageParams, page_params
from app.core.response import ApiResponse, success_response
from app.db.models.user import User
from app.db.session import get_db
from app.modules.costs.schemas import CostRecordOut, CostSummaryOut
from app.modules.costs.service import CostService

router = APIRouter(tags=["Costs"])


@router.get("/costs", response_model=ApiResponse[Page[CostRecordOut]])
async def list_costs(
    project_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
    model_type: str | None = None,
    source: str | None = None,
    from_at: datetime | None = Query(default=None, alias="from"),
    to_at: datetime | None = Query(default=None, alias="to"),
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ApiResponse[Page[CostRecordOut]]:
    items, total = await CostService(session).list(
        user_id=current_user.id,
        project_id=project_id,
        job_id=job_id,
        model_type=model_type,
        source=source,
        from_at=from_at,
        to_at=to_at,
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


@router.get("/costs/summary", response_model=ApiResponse[CostSummaryOut])
async def cost_summary(
    range_key: Literal["TODAY", "LAST_7_DAYS", "LAST_30_DAYS", "CUSTOM"] = Query(
        default="TODAY",
        alias="range",
    ),
    from_at: datetime | None = Query(default=None, alias="from"),
    to_at: datetime | None = Query(default=None, alias="to"),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ApiResponse[CostSummaryOut]:
    return success_response(
        await CostService(session).summary(
            user_id=current_user.id,
            range_key=range_key,
            from_at=from_at,
            to_at=to_at,
        )
    )


@router.get(
    "/projects/{project_id}/costs",
    response_model=ApiResponse[Page[CostRecordOut]],
)
async def project_costs(
    project_id: uuid.UUID,
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ApiResponse[Page[CostRecordOut]]:
    items, total = await CostService(session).list(
        user_id=current_user.id,
        project_id=project_id,
        job_id=None,
        model_type=None,
        source=None,
        from_at=None,
        to_at=None,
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


@router.get("/jobs/{job_id}/costs", response_model=ApiResponse[Page[CostRecordOut]])
async def job_costs(
    job_id: uuid.UUID,
    pagination: PageParams = Depends(page_params),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ApiResponse[Page[CostRecordOut]]:
    items, total = await CostService(session).list(
        user_id=current_user.id,
        project_id=None,
        job_id=job_id,
        model_type=None,
        source=None,
        from_at=None,
        to_at=None,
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
