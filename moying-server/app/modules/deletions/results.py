"""删除/恢复逐项结果构造。"""

from __future__ import annotations

import uuid

from app.api.v1.common import DeleteResult, RestoreResult
from app.core.constants import DeleteStatus, RestoreStatus
from app.core.error_codes import ErrorCode
from app.modules.deletions.schemas import BatchDeleteItemRequest, BatchRestoreItemRequest
from app.utils.datetime import utc_now


def scope_results(
    root_id: uuid.UUID,
    batch_id: uuid.UUID,
    status: DeleteStatus,
    scope: list,
) -> list[DeleteResult]:
    results = []
    for index, (kind, item) in enumerate(scope):
        cascade = index > 0
        results.append(
            DeleteResult(
                resource_type=kind,
                resource_id=item.id,
                status=status,
                parent_resource_id=root_id if cascade else None,
                cascade=cascade,
                pending_reason=(
                    "WAITING_JOB_CANCELLATION" if status == DeleteStatus.PENDING else None
                ),
                message=(
                    "等待关联任务安全终止" if status == DeleteStatus.PENDING else "已标记软删除"
                ),
                deletion_batch_id=batch_id,
            )
        )
    return results


def pending_payload(
    resource_type: str,
    resource_id: uuid.UUID,
    batch_id: uuid.UUID,
    status: DeleteStatus,
    scope: list,
) -> dict:
    return {
        "root_resource_type": resource_type,
        "root_resource_id": str(resource_id),
        "deletion_batch_id": str(batch_id),
        "status": status.value,
        "items": [
            {
                "resource_type": kind,
                "resource_id": str(item.id),
                "cascade": index > 0,
            }
            for index, (kind, item) in enumerate(scope)
        ],
    }


def deleted_result(root, resource_type: str, batch_id) -> DeleteResult:
    return DeleteResult(
        resource_type=resource_type,
        resource_id=root.id,
        status=DeleteStatus.DELETED,
        message="资源已软删除",
        deletion_batch_id=batch_id,
    )


def rejected_result(item: BatchDeleteItemRequest, exc: Exception) -> DeleteResult:
    return DeleteResult(
        resource_type=item.resource_type,
        resource_id=item.resource_id,
        status=DeleteStatus.REJECTED,
        error_code=getattr(exc, "error_code", ErrorCode.RESOURCE_STATE_CONFLICT),
        message=getattr(exc, "message", "删除失败"),
    )


def restored_result(root, resource_type: str, message: str) -> RestoreResult:
    return RestoreResult(
        resource_type=resource_type,
        resource_id=root.id,
        status=RestoreStatus.RESTORED,
        restored_at=utc_now(),
        message=message,
    )


def rejected_restore_result(
    item: BatchRestoreItemRequest,
    exc: Exception,
) -> RestoreResult:
    return RestoreResult(
        resource_type=item.resource_type,
        resource_id=item.resource_id,
        status=RestoreStatus.REJECTED,
        error_code=getattr(exc, "error_code", ErrorCode.RESTORE_CONFLICT),
        message=getattr(exc, "message", "恢复失败"),
    )
