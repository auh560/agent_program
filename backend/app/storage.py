import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import ValidationError

from .config import OUTPUTS_DIR
from .models import FlowchartSpec, FlowchartStatus, LayoutedFlowchart, OutputFormat


logger = logging.getLogger(__name__)


# 生成一次流程图任务的唯一 id。
def generate_flowchart_id() -> str:
    return f"fc_{uuid4().hex[:12]}"


# 根据流程图 id 创建输出目录。
def create_flowchart_output_dir(flowchart_id: str) -> Path:
    output_dir = OUTPUTS_DIR / flowchart_id
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


# 通过临时文件原子写入 JSON，避免中途中断留下不完整内容。
def write_json_file(path: Path, data: Any) -> None:
    temporary_path = path.with_suffix(f"{path.suffix}.tmp")
    temporary_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary_path.replace(path)


# 保存校验后的逻辑结构和带坐标的布局结果，供质量分析使用。
def save_flowchart_artifacts(
    output_dir: Path,
    spec: FlowchartSpec,
    layouted: LayoutedFlowchart,
) -> None:
    write_json_file(output_dir / "spec.json", spec.model_dump(mode="json"))
    write_json_file(output_dir / "layout.json", layouted.model_dump(mode="json"))


# 保存流程图生成结果的元数据。
def save_flowchart_metadata(
    flowchart_id: str,
    title: str,
    output_format: OutputFormat,
    file_path: Path,
    nodes_count: int,
    edges_count: int,
) -> FlowchartStatus:
    # JSON 里保存字符串路径，避免直接序列化 Path 对象。
    status = FlowchartStatus(
        flowchart_id=flowchart_id,
        title=title,
        output_format=output_format,
        file_path=str(file_path),
        created_at=datetime.now(timezone.utc).isoformat(),
        nodes_count=nodes_count,
        edges_count=edges_count,
    )

    write_json_file(file_path.parent / "metadata.json", status.model_dump(mode="json"))

    return status


# 根据流程图 id 读取已保存的元数据。
def load_flowchart_metadata(flowchart_id: str) -> dict[str, Any] | None:
    metadata_path = OUTPUTS_DIR / flowchart_id / "metadata.json"
    if not metadata_path.exists():
        return None

    return json.loads(metadata_path.read_text(encoding="utf-8"))


# 读取全部有效的流程图元数据，并按创建时间从新到旧排列。
def list_flowchart_metadata() -> list[FlowchartStatus]:
    flowcharts: list[FlowchartStatus] = []

    for metadata_path in OUTPUTS_DIR.glob("*/metadata.json"):
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            flowcharts.append(FlowchartStatus.model_validate(metadata))
        except (OSError, UnicodeError, json.JSONDecodeError, ValidationError) as exc:
            # 单条历史记录损坏时跳过，避免影响其他正常记录的查询。
            logger.warning("Skipped invalid flowchart metadata %s: %s", metadata_path, exc)

    flowcharts.sort(key=lambda item: item.created_at, reverse=True)
    return flowcharts
