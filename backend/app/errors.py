import logging
from typing import Any

from fastapi import HTTPException as FastAPIHTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .models import ErrorDetail, ErrorResponse


logger = logging.getLogger(__name__)


class APIError(FastAPIHTTPException):
    # 创建带业务错误码的 API 异常。
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: Any | None = None,
    ) -> None:
        super().__init__(status_code=status_code, detail=message)
        self.code = code
        self.message = message
        self.details = details


# 删除校验错误中不适合直接返回 JSON 的内部上下文字段。
def normalize_validation_errors(errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {key: value for key, value in error.items() if key not in {"ctx", "url"}}
        for error in errors
    ]


# 构造所有错误接口共用的 JSON 响应。
def build_error_response(
    status_code: int,
    code: str,
    message: str,
    details: Any | None = None,
) -> JSONResponse:
    response = ErrorResponse(
        error=ErrorDetail(code=code, message=message, details=details),
    )
    return JSONResponse(
        status_code=status_code,
        content=jsonable_encoder(response.model_dump(exclude_none=True)),#model_dump() 是 Pydantic 模型的方法，用来把模型对象转换成 Python 字典。
    )


# 将业务异常转换成统一错误响应。
async def api_error_handler(request: Request, exc: APIError) -> JSONResponse:
    return build_error_response(
        status_code=exc.status_code,
        code=exc.code,
        message=exc.message,
        details=exc.details,
    )


# 将 FastAPI 请求参数校验错误转换成统一错误响应。
async def request_validation_error_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    return build_error_response(
        status_code=422,
        code="REQUEST_VALIDATION_ERROR",
        message="request validation failed",
        details=normalize_validation_errors(exc.errors()),
    )


# 统一处理框架产生的普通 HTTP 异常，例如访问不存在的路由。
async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    message = exc.detail if isinstance(exc.detail, str) else "HTTP request failed"
    details = None if isinstance(exc.detail, str) else exc.detail
    return build_error_response(
        status_code=exc.status_code,
        code=f"HTTP_{exc.status_code}",
        message=message,
        details=details,
    )


# 记录未预料异常的完整堆栈，并向前端返回不泄露内部信息的错误。
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error(
        "Unhandled error for %s %s",
        request.method,
        request.url.path,
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    return build_error_response(
        status_code=500,
        code="INTERNAL_SERVER_ERROR",
        message="internal server error",
    )
