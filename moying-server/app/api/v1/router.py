"""v1 路由聚合。"""

from fastapi import APIRouter

from app.api.v1.health import router as health_router
from app.modules.assets.router import router as assets_router
from app.modules.auth.router import router as auth_router
from app.modules.costs.router import router as costs_router
from app.modules.deletions.router import router as deletions_router
from app.modules.episodes.router import router as episodes_router
from app.modules.images.router import router as images_router
from app.modules.jobs.router import router as jobs_router
from app.modules.model_configs.router import router as model_config_router
from app.modules.novels.router import router as novels_router
from app.modules.preferences.router import router as preferences_router
from app.modules.projects.router import router as projects_router
from app.modules.prompts.router import router as prompts_router
from app.modules.replacements.router import router as replacements_router
from app.modules.scripts.router import router as scripts_router
from app.modules.storyboards.router import router as storyboards_router
from app.modules.videos.router import router as videos_router
from app.realtime.sse_router import router as sse_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(projects_router)
api_router.include_router(replacements_router)
api_router.include_router(novels_router)
api_router.include_router(scripts_router)
api_router.include_router(episodes_router)
api_router.include_router(storyboards_router)
api_router.include_router(assets_router)
api_router.include_router(costs_router)
api_router.include_router(deletions_router)
api_router.include_router(model_config_router)
api_router.include_router(preferences_router)
api_router.include_router(prompts_router)
api_router.include_router(jobs_router)
api_router.include_router(images_router)
api_router.include_router(videos_router)
api_router.include_router(sse_router)
