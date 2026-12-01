"""Prompt management HTTP routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.response import ApiResponse, success_response
from app.db.models.user import User
from app.db.session import get_db
from app.modules.prompts.schemas import PromptTemplateOut, PromptTemplateUpdate
from app.modules.prompts.service import PromptTemplateService

router = APIRouter(prefix="/prompts", tags=["Prompt Templates"])


@router.get("", response_model=ApiResponse[list[PromptTemplateOut]])
async def list_prompt_templates(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ApiResponse[list[PromptTemplateOut]]:
    return success_response(
        await PromptTemplateService(session).list(current_user.id)
    )


@router.put(
    "/{prompt_key}",
    response_model=ApiResponse[PromptTemplateOut],
)
async def save_prompt_template(
    prompt_key: str,
    payload: PromptTemplateUpdate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ApiResponse[PromptTemplateOut]:
    template = await PromptTemplateService(session).save(
        current_user.id,
        prompt_key,
        payload.content,
    )
    await session.commit()
    return success_response(template)


@router.delete(
    "/{prompt_key}",
    response_model=ApiResponse[PromptTemplateOut],
)
async def restore_prompt_template(
    prompt_key: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ApiResponse[PromptTemplateOut]:
    template = await PromptTemplateService(session).restore(
        current_user.id,
        prompt_key,
    )
    await session.commit()
    return success_response(template)
