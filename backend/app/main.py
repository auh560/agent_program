from pathlib import Path

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import OUTPUTS_DIR, get_settings
from .errors import (
    APIError,
    api_error_handler,
    http_exception_handler,
    normalize_validation_errors,
    request_validation_error_handler,
    unhandled_exception_handler,
)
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


@app.get("/health")
# 返回服务健康状态，供前端或部署平台检查。
def health() -> dict[str, str]:
    return {"status": "ok"}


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
