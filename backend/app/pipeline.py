from pathlib import Path

from .layout_engine import layout_flowchart
from .models import FlowchartStatus, OutputFormat
from .parser_agent import parse_flowchart_from_text
from .renderers.drawio_renderer import render_drawio
from .storage import (
    create_flowchart_output_dir,
    generate_flowchart_id,
    save_flowchart_metadata,
)


class UnsupportedOutputFormatError(ValueError):
    pass


# 根据输出格式生成目标文件路径。
def build_output_path(output_dir: Path, output_format: OutputFormat) -> Path:
    if output_format == OutputFormat.DRAWIO:
        return output_dir / "flowchart.drawio"

    raise UnsupportedOutputFormatError(f"unsupported output format: {output_format}")


# 从用户文字生成流程图文件，并返回内部保存状态。
def generate_flowchart_from_text(
    text: str,
    output_format: OutputFormat = OutputFormat.DRAWIO,
) -> FlowchartStatus:
    # 先完成解析和布局，成功后再创建输出目录，避免失败留下空目录。
    spec = parse_flowchart_from_text(text)
    layouted = layout_flowchart(spec)

    flowchart_id = generate_flowchart_id()
    output_dir = create_flowchart_output_dir(flowchart_id)
    output_path = build_output_path(output_dir, output_format)

    if output_format == OutputFormat.DRAWIO:
        render_drawio(layouted, output_path)
    else:
        raise UnsupportedOutputFormatError(f"unsupported output format: {output_format}")

    return save_flowchart_metadata(
        flowchart_id=flowchart_id,
        title=spec.title,
        output_format=output_format,
        file_path=output_path,
        nodes_count=len(spec.nodes),
        edges_count=len(spec.edges),
    )
