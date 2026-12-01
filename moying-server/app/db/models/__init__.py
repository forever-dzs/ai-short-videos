"""集中导入全部 ORM 模型，确保 Alembic 元数据完整。"""

from app.db.models.asset import Asset, AssetVersion, ShotAssetRelation
from app.db.models.cost import CostRecord
from app.db.models.deletion import DeletionBatch
from app.db.models.episode import Episode, EpisodeVersion
from app.db.models.event import EventCursor, SSEEvent
from app.db.models.idempotency import IdempotencyRecord
from app.db.models.job import Job, JobAttempt, ProviderTask
from app.db.models.media import MediaObject
from app.db.models.novel import Novel, NovelChapter
from app.db.models.project import Project
from app.db.models.prompt import UserPromptTemplate
from app.db.models.script import Script, ScriptVersion
from app.db.models.shot import Shot, ShotVersion
from app.db.models.user import AuthSession, ModelConfig, User, UserPreference
from app.db.models.video import EpisodeVideo, VideoGenerationBatch, VideoSegment
from app.db.models.workflow import GraphRun

__all__ = [
    "Asset",
    "AssetVersion",
    "AuthSession",
    "CostRecord",
    "DeletionBatch",
    "Episode",
    "EpisodeVersion",
    "EpisodeVideo",
    "EventCursor",
    "GraphRun",
    "IdempotencyRecord",
    "Job",
    "JobAttempt",
    "MediaObject",
    "ModelConfig",
    "Novel",
    "NovelChapter",
    "Project",
    "ProviderTask",
    "UserPromptTemplate",
    "SSEEvent",
    "Script",
    "ScriptVersion",
    "Shot",
    "ShotVersion",
    "ShotAssetRelation",
    "User",
    "UserPreference",
    "VideoGenerationBatch",
    "VideoSegment",
]
