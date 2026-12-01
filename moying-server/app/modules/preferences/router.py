"""User generation preference HTTP routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.response import ApiResponse, success_response
from app.db.models.user import User
from app.db.session import get_db
from app.modules.preferences.schemas import UserPreferenceOut, UserPreferenceUpdate
from app.modules.preferences.service import UserPreferenceService

router = APIRouter(prefix="/preferences", tags=["Preferences"])


@router.get("", response_model=ApiResponse[UserPreferenceOut])
async def get_preferences(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ApiResponse[UserPreferenceOut]:
    preference = await UserPreferenceService(session).get(current_user.id)
    await session.commit()
    return success_response(preference)


@router.put("", response_model=ApiResponse[UserPreferenceOut])
async def update_preferences(
    payload: UserPreferenceUpdate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ApiResponse[UserPreferenceOut]:
    preference = await UserPreferenceService(session).update(current_user.id, payload)
    await session.commit()
    return success_response(preference)
