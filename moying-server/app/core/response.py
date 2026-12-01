"""统一 JSON 响应信封。"""

from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class ApiResponse(BaseModel, Generic[T]):
    """所有普通 JSON API 的最外层响应结构。"""

    model_config = ConfigDict(extra="forbid")

    code: int = 200
    message: str = "成功"
    data: T


class ApiErrorData(BaseModel):
    """错误信封中的 data 结构。"""

    error_code: str
    retryable: bool = False
    details: dict = Field(default_factory=dict)
    trace_id: str


def success_response(data: T, message: str = "成功") -> ApiResponse[T]:
    """构造成功信封；不要由 Router 手工拼字典。"""
    return ApiResponse[T](code=200, message=message, data=data)
