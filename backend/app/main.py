from pathlib import Path

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import OUTPUTS_DIR, get_settings
from .conversation_models import (
    Conversation,
    ConversationCreateRequest,
    ConversationExportRequest,
    ConversationExportResponse,
    ConversationResponse,
    ConversationSummaryResponse,
    FlowchartRevisionResponse,
)
from .conversation_service import (
    ConversationAlreadyInitializedError,
    ConversationExportNotFoundError,
    ConversationExportResult,
    export_conversation_revision,
    get_conversation_export,
    initialize_conversation_from_image,
    process_conversation_text_message,
)
from .conversation_storage import (
    ConversationNotFoundError,
    ConversationRevisionNotFoundError,
    ConversationStorageError,
    create_conversation,
    get_preview_path,
    list_conversations,
    load_conversation,
)
from .errors import (
    APIError,
    api_error_handler,
    http_exception_handler,
    normalize_validation_errors,
    request_validation_error_handler,
    unhandled_exception_handler,
)
from .edit_agent import FlowchartEditPlanningError
from .llm_client import ConfigError, LLMAPIError, LLMResponseError
from .models import FlowchartCreateRequest, FlowchartResponse, FlowchartStatus, OutputFormat
from .image_parser_agent import InvalidFlowchartImageError, MAX_IMAGE_BYTES
from .pipeline import (
    UnsupportedOutputFormatError,
    generate_flowchart_from_image,
    generate_flowchart_from_text,
)
from .storage import list_flowchart_metadata, load_flowchart_metadata


app = FastAPI(
    title="Flowchart Agent API",
    description="Generate editable flowchart files from text or images.",
    version="0.1.0",
)

settings = get_settings()

# 允许配置中的网页前端跨域调用 API。
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_exception_handler(APIError, api_error_handler)
app.add_exception_handler(RequestValidationError, request_validation_error_handler)
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)


# 将包含本地文件路径的内部状态转换成可安全返回给前端的数据。
def build_flowchart_response(status: FlowchartStatus) -> FlowchartResponse:
    return FlowchartResponse(
        flowchart_id=status.flowchart_id,
        title=status.title,
        output_format=status.output_format,
        download_url=f"/flowcharts/{status.flowchart_id}/download",
        created_at=status.created_at,
        nodes_count=status.nodes_count,
        edges_count=status.edges_count,
    )


def build_conversation_response(conversation: Conversation) -> ConversationResponse:
    """把内部会话记录转换为不暴露本地文件路径的 API 响应。"""
    revision_responses = [
        FlowchartRevisionResponse(
            **revision.model_dump(),
            preview_url=(
                f"/conversations/{conversation.conversation_id}"
                f"/revisions/{revision.revision_number}/preview"
            ),
        )
        for revision in conversation.revisions
    ]
    current_preview_url = (
        f"/conversations/{conversation.conversation_id}/preview"
        if conversation.current_revision is not None
        else None
    )
    return ConversationResponse(
        conversation_id=conversation.conversation_id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        current_revision=conversation.current_revision,
        current_preview_url=current_preview_url,
        messages=conversation.messages,
        revisions=revision_responses,
    )


def build_conversation_export_response(
    result: ConversationExportResult,
) -> ConversationExportResponse:
    """构造不暴露本地导出路径的下载响应。"""
    download_url = (
        f"/conversations/{result.conversation_id}"
        f"/revisions/{result.revision_number}"
        f"/exports/{result.output_format.value}/download"
    )
    return ConversationExportResponse(
        conversation_id=result.conversation_id,
        revision_number=result.revision_number,
        output_format=result.output_format,
        download_url=download_url,
    )


def build_conversation_summary(
    conversation: Conversation,
) -> ConversationSummaryResponse:
    """构造侧边栏会话列表所需的轻量摘要。"""
    return ConversationSummaryResponse(
        conversation_id=conversation.conversation_id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        current_revision=conversation.current_revision,
    )


@app.get("/health")
# 返回服务健康状态，供前端或部署平台检查。
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/conversations", status_code=201)
def create_conversation_endpoint(
    request: ConversationCreateRequest,
) -> ConversationResponse:
    """创建一个用于多轮生成和修改流程图的空会话。"""
    try:
        conversation = create_conversation(request.title)
        return build_conversation_response(conversation)
    except ConversationStorageError as exc:
        raise APIError(500, "CONVERSATION_STORAGE_ERROR", str(exc)) from exc


@app.get("/conversations")
def list_conversation_endpoints() -> list[ConversationSummaryResponse]:
    """返回按最近更新时间排序的会话摘要。"""
    return [
        build_conversation_summary(conversation)
        for conversation in list_conversations()
    ]


@app.get("/conversations/{conversation_id}")
def get_conversation_endpoint(conversation_id: str) -> ConversationResponse:
    """查询会话消息、版本列表和当前预览地址。"""
    try:
        return build_conversation_response(load_conversation(conversation_id))
    except ConversationNotFoundError as exc:
        raise APIError(404, "CONVERSATION_NOT_FOUND", "conversation not found") from exc
    except ConversationStorageError as exc:
        raise APIError(500, "CONVERSATION_STORAGE_ERROR", str(exc)) from exc


@app.post("/conversations/{conversation_id}/messages")
async def create_conversation_message(
    conversation_id: str,
    text: str | None = Form(default=None),
    image: UploadFile | None = File(default=None),
) -> ConversationResponse:
    """提交首条文字或图片消息，并生成第一个可预览版本。"""
    normalized_text = text.strip() if text else ""
    if image is None and not normalized_text:
        raise APIError(400, "EMPTY_MESSAGE", "text or image is required")

    try:
        if image is None:
            conversation = await run_in_threadpool(
                process_conversation_text_message,
                conversation_id,
                normalized_text,
            )
        else:
            if image.content_type not in {"image/png", "image/jpeg"}:
                raise APIError(
                    400,
                    "UNSUPPORTED_IMAGE_TYPE",
                    "only PNG and JPEG images are supported",
                )

            image_bytes = await image.read(MAX_IMAGE_BYTES + 1)
            filename = image.filename or "flowchart image"
            await image.close()
            message_content = normalized_text or f"上传流程图图片：{filename}"
            conversation = await run_in_threadpool(
                initialize_conversation_from_image,
                conversation_id,
                image_bytes,
                message_content,
            )

        return build_conversation_response(conversation)
    except ConversationNotFoundError as exc:
        raise APIError(404, "CONVERSATION_NOT_FOUND", "conversation not found") from exc
    except ConversationAlreadyInitializedError as exc:
        raise APIError(
            409,
            "CONVERSATION_ALREADY_INITIALIZED",
            str(exc),
        ) from exc
    except InvalidFlowchartImageError as exc:
        raise APIError(400, "INVALID_FLOWCHART_IMAGE", str(exc)) from exc
    except ConfigError as exc:
        raise APIError(500, "CONFIGURATION_ERROR", str(exc)) from exc
    except LLMAPIError as exc:
        error_code = "VISION_API_ERROR" if image is not None else "LLM_API_ERROR"
        raise APIError(502, error_code, str(exc)) from exc
    except LLMResponseError as exc:
        error_code = "VISION_RESPONSE_ERROR" if image is not None else "LLM_RESPONSE_ERROR"
        raise APIError(502, error_code, str(exc)) from exc
    except FlowchartEditPlanningError as exc:
        raise APIError(502, "FLOWCHART_EDIT_PLAN_ERROR", str(exc)) from exc
    except ValidationError as exc:
        raise APIError(
            502,
            "FLOWCHART_VALIDATION_ERROR",
            "model output failed flowchart validation",
            normalize_validation_errors(exc.errors()),
        ) from exc
    except ConversationStorageError as exc:
        raise APIError(500, "CONVERSATION_STORAGE_ERROR", str(exc)) from exc
    except ValueError as exc:
        raise APIError(400, "INVALID_REQUEST", str(exc)) from exc


@app.get("/conversations/{conversation_id}/preview")
def preview_current_conversation_revision(conversation_id: str) -> FileResponse:
    """在浏览器中展示会话当前版本的 SVG 预览。"""
    try:
        conversation = load_conversation(conversation_id)
        if conversation.current_revision is None:
            raise ConversationRevisionNotFoundError("conversation has no revision")
        return build_preview_response(
            get_preview_path(conversation_id, conversation.current_revision)
        )
    except ConversationNotFoundError as exc:
        raise APIError(404, "CONVERSATION_NOT_FOUND", "conversation not found") from exc
    except ConversationRevisionNotFoundError as exc:
        raise APIError(404, "REVISION_PREVIEW_NOT_FOUND", "preview not found") from exc
    except ConversationStorageError as exc:
        raise APIError(500, "CONVERSATION_STORAGE_ERROR", str(exc)) from exc


@app.get(
    "/conversations/{conversation_id}/revisions/{revision_number}/preview"
)
def preview_conversation_revision(
    conversation_id: str,
    revision_number: int,
) -> FileResponse:
    """在浏览器中展示指定历史版本的 SVG 预览。"""
    try:
        return build_preview_response(
            get_preview_path(conversation_id, revision_number)
        )
    except ConversationNotFoundError as exc:
        raise APIError(404, "CONVERSATION_NOT_FOUND", "conversation not found") from exc
    except ConversationRevisionNotFoundError as exc:
        raise APIError(404, "REVISION_PREVIEW_NOT_FOUND", "preview not found") from exc


def build_preview_response(preview_path: Path) -> FileResponse:
    """返回以内联方式打开的 SVG，避免浏览器直接下载预览文件。"""
    return FileResponse(
        path=preview_path,
        media_type="image/svg+xml",
        headers={"Content-Disposition": 'inline; filename="preview.svg"'},
    )


@app.post("/conversations/{conversation_id}/exports", status_code=201)
async def create_conversation_export(
    conversation_id: str,
    request: ConversationExportRequest,
) -> ConversationExportResponse:
    """把当前或指定历史版本按需导出为 Draw.io 或 PPTX。"""
    try:
        result = await run_in_threadpool(
            export_conversation_revision,
            conversation_id,
            request.output_format,
            request.revision_number,
        )
        return build_conversation_export_response(result)
    except ConversationNotFoundError as exc:
        raise APIError(404, "CONVERSATION_NOT_FOUND", "conversation not found") from exc
    except ConversationRevisionNotFoundError as exc:
        raise APIError(404, "CONVERSATION_REVISION_NOT_FOUND", "revision not found") from exc
    except UnsupportedOutputFormatError as exc:
        raise APIError(400, "UNSUPPORTED_OUTPUT_FORMAT", str(exc)) from exc
    except ConversationStorageError as exc:
        raise APIError(500, "CONVERSATION_STORAGE_ERROR", str(exc)) from exc


@app.get(
    "/conversations/{conversation_id}/revisions/{revision_number}"
    "/exports/{output_format}/download"
)
def download_conversation_export(
    conversation_id: str,
    revision_number: int,
    output_format: OutputFormat,
) -> FileResponse:
    """下载已经生成的会话版本文件。"""
    try:
        result = get_conversation_export(
            conversation_id,
            revision_number,
            output_format,
        )
    except ConversationNotFoundError as exc:
        raise APIError(404, "CONVERSATION_NOT_FOUND", "conversation not found") from exc
    except ConversationRevisionNotFoundError as exc:
        raise APIError(404, "CONVERSATION_REVISION_NOT_FOUND", "revision not found") from exc
    except ConversationExportNotFoundError as exc:
        raise APIError(404, "CONVERSATION_EXPORT_NOT_FOUND", "export not found") from exc

    media_type = (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        if output_format == OutputFormat.PPTX
        else "application/xml"
    )
    return FileResponse(
        path=result.file_path,
        filename=f"flowchart-r{revision_number}.{output_format.value}",
        media_type=media_type,
    )


@app.post("/flowcharts")
# 接收用户流程描述，生成可编辑流程图文件。
def create_flowchart(request: FlowchartCreateRequest) -> FlowchartResponse:
    try:
        status = generate_flowchart_from_text(
            text=request.text,
            output_format=request.output_format,
        )
        return build_flowchart_response(status)
    except UnsupportedOutputFormatError as exc:
        raise APIError(400, "UNSUPPORTED_OUTPUT_FORMAT", str(exc)) from exc
    except ConfigError as exc:
        raise APIError(500, "CONFIGURATION_ERROR", str(exc)) from exc
    except LLMAPIError as exc:
        raise APIError(502, "LLM_API_ERROR", str(exc)) from exc
    except LLMResponseError as exc:
        raise APIError(502, "LLM_RESPONSE_ERROR", str(exc)) from exc
    except ValidationError as exc:
        raise APIError(
            502,
            "FLOWCHART_VALIDATION_ERROR",
            "model output failed flowchart validation",
            normalize_validation_errors(exc.errors()),
        ) from exc
    except ValueError as exc:
        raise APIError(400, "INVALID_REQUEST", str(exc)) from exc


@app.post("/flowcharts/from-image")
# 接收清晰流程图图片，保留原图结构和布局并生成可编辑文件。
async def create_flowchart_from_image(
    image: UploadFile = File(...),
    output_format: OutputFormat = Form(OutputFormat.DRAWIO),
) -> FlowchartResponse:
    if image.content_type not in {"image/png", "image/jpeg"}:
        raise APIError(400, "UNSUPPORTED_IMAGE_TYPE", "only PNG and JPEG images are supported")

    image_bytes = await image.read(MAX_IMAGE_BYTES + 1)
    await image.close()

    try:
        status = await run_in_threadpool(
            generate_flowchart_from_image,
            image_bytes,
            output_format,
        )
        return build_flowchart_response(status)
    except InvalidFlowchartImageError as exc:
        raise APIError(400, "INVALID_FLOWCHART_IMAGE", str(exc)) from exc
    except UnsupportedOutputFormatError as exc:
        raise APIError(400, "UNSUPPORTED_OUTPUT_FORMAT", str(exc)) from exc
    except ConfigError as exc:
        raise APIError(500, "CONFIGURATION_ERROR", str(exc)) from exc
    except LLMAPIError as exc:
        raise APIError(502, "VISION_API_ERROR", str(exc)) from exc
    except LLMResponseError as exc:
        raise APIError(502, "VISION_RESPONSE_ERROR", str(exc)) from exc
    except ValidationError as exc:
        raise APIError(
            502,
            "FLOWCHART_VALIDATION_ERROR",
            "vision model output failed flowchart validation",
            normalize_validation_errors(exc.errors()),
        ) from exc
    except ValueError as exc:
        raise APIError(400, "INVALID_REQUEST", str(exc)) from exc


@app.get("/flowcharts")
# 查询全部历史生成记录，并按创建时间从新到旧返回。
def list_flowcharts() -> list[FlowchartResponse]:
    return [build_flowchart_response(status) for status in list_flowchart_metadata()]


@app.get("/flowcharts/{flowchart_id}")
# 根据 flowchart_id 查询已生成流程图的元数据。
def get_flowchart(flowchart_id: str) -> FlowchartResponse:
    metadata = load_flowchart_metadata(flowchart_id)
    if metadata is None:
        raise APIError(404, "FLOWCHART_NOT_FOUND", "flowchart not found")

    status = FlowchartStatus.model_validate(metadata)
    return build_flowchart_response(status)


@app.get("/flowcharts/{flowchart_id}/download")
# 根据 flowchart_id 下载已生成的流程图文件。
def download_flowchart(flowchart_id: str) -> FileResponse:
    metadata = load_flowchart_metadata(flowchart_id)
    if metadata is None:
        raise APIError(404, "FLOWCHART_NOT_FOUND", "flowchart not found")

    status = FlowchartStatus.model_validate(metadata)
    file_path = Path(status.file_path).resolve()
    outputs_dir = OUTPUTS_DIR.resolve()
    # 防止 metadata 中的路径越权访问 outputs 目录外的文件。
    if not file_path.is_relative_to(outputs_dir) or not file_path.exists():
        raise APIError(404, "FLOWCHART_FILE_NOT_FOUND", "flowchart file not found")

    return FileResponse(
        path=file_path,
        filename=file_path.name,
        media_type="application/octet-stream",
    )
