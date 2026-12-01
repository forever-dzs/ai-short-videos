"""全局常量和冻结枚举；数据库 CHECK 与 API 字典必须与此一致。"""

from enum import StrEnum


class UserStatus(StrEnum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"
    PENDING = "PENDING"


class ModelType(StrEnum):
    LLM = "LLM"
    IMAGE = "IMAGE"
    VIDEO = "VIDEO"


class ModelTestResultStatus(StrEnum):
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class JobStatus(StrEnum):
    PENDING = "PENDING"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    WAITING_PROVIDER = "WAITING_PROVIDER"
    WAITING_REVIEW = "WAITING_REVIEW"
    CANCELLING = "CANCELLING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


TERMINAL_JOB_STATUSES = {
    JobStatus.SUCCEEDED,
    JobStatus.FAILED,
    JobStatus.CANCELLED,
}


class JobAttemptStatus(StrEnum):
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class ProviderTaskStatus(StrEnum):
    CREATED = "CREATED"
    SUBMITTED = "SUBMITTED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCEL_REQUESTED = "CANCEL_REQUESTED"
    CANCELLED = "CANCELLED"
    UNKNOWN = "UNKNOWN"


class MediaObjectStatus(StrEnum):
    UPLOADING = "UPLOADING"
    READY = "READY"
    FAILED = "FAILED"
    DELETE_PENDING = "DELETE_PENDING"
    DELETED = "DELETED"


class AIGCLabelStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    APPLIED = "APPLIED"
    FAILED = "FAILED"


class ProjectStatus(StrEnum):
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class NovelParseStatus(StrEnum):
    UPLOADING = "UPLOADING"
    UPLOADED = "UPLOADED"
    PARSING = "PARSING"
    PARSED = "PARSED"
    FAILED = "FAILED"


class ShotStatus(StrEnum):
    DRAFT = "DRAFT"
    READY = "READY"
    GENERATING = "GENERATING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class ReviewStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    NEEDS_REVISION = "NEEDS_REVISION"
    REJECTED = "REJECTED"


class AssetType(StrEnum):
    CHARACTER = "CHARACTER"
    SCENE = "SCENE"
    PROP = "PROP"


class AssetStatus(StrEnum):
    ACTIVE = "ACTIVE"
    GENERATING = "GENERATING"
    FAILED = "FAILED"


class VideoSegmentStatus(StrEnum):
    PENDING = "PENDING"
    PLANNED = "PLANNED"
    SUBMITTING = "SUBMITTING"
    WAITING_PROVIDER = "WAITING_PROVIDER"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class EpisodeVideoStatus(StrEnum):
    COMPOSING = "COMPOSING"
    PROCESSING_LABEL = "PROCESSING_LABEL"
    READY = "READY"
    FAILED = "FAILED"


class CostSource(StrEnum):
    ESTIMATED = "ESTIMATED"
    PROVIDER_REPORTED = "PROVIDER_REPORTED"


class IdempotencyState(StrEnum):
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class DeleteStatus(StrEnum):
    DELETED = "DELETED"
    REJECTED = "REJECTED"
    PENDING = "PENDING"


class RestoreStatus(StrEnum):
    RESTORED = "RESTORED"
    REJECTED = "REJECTED"
    PENDING = "PENDING"


class DurationStrategy(StrEnum):
    AI_ADAPTIVE = "AI_ADAPTIVE"
    FIXED = "FIXED"


SSE_JOB_EVENT_TYPES = (
    "job.created",
    "job.queued",
    "job.started",
    "job.progress",
    "job.stage_changed",
    "job.waiting_provider",
    "job.waiting_review",
    "job.succeeded",
    "job.failed",
    "job.cancelling",
    "job.cancelled",
)
