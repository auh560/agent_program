from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .image_parser_agent import parse_flowchart_from_image
from .layout_engine import layout_flowchart
from .models import FlowchartSpec, FlowchartStatus, LayoutedFlowchart, OutputFormat
from .parser_agent import parse_flowchart_from_text
from .renderers.drawio_renderer import render_drawio
from .renderers.pptx_renderer import render_pptx
from .storage import (
    create_flowchart_output_dir,
    generate_flowchart_id,
    save_flowchart_artifacts,
    save_flowchart_metadata,
)


class UnsupportedOutputFormatError(ValueError):
    pass


@dataclass(frozen=True)
class RendererConfig:
    filename: str
    render: Callable[[LayoutedFlowchart, Path], Path]


RENDERERS = {
    OutputFormat.DRAWIO: RendererConfig(filename="flowchart.drawio", render=render_drawio),
    OutputFormat.PPTX: RendererConfig(filename="flowchart.pptx", render=render_pptx),
}


# 在调用模型前确认输出格式已有对应 Renderer，避免浪费 API token。
def validate_output_format(output_format: OutputFormat) -> None:
    if output_format not in RENDERERS:
        raise UnsupportedOutputFormatError(f"unsupported output format: {output_format}")


# 根据输出格式生成目标文件路径。
def build_output_path(output_dir: Path, output_format: OutputFormat) -> Path:
    renderer = RENDERERS.get(output_format)
    if renderer is not None:
        return output_dir / renderer.filename

    raise UnsupportedOutputFormatError(f"unsupported output format: {output_format}")


def render_flowchart_to_path(
    layouted: LayoutedFlowchart,
    output_format: OutputFormat,
    output_path: Path,
) -> Path:
    """使用注册渲染器把同一份布局输出到指定文件。"""
    renderer = RENDERERS.get(output_format)
    if renderer is None:
        raise UnsupportedOutputFormatError(
            f"unsupported output format: {output_format}"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    return renderer.render(layouted, output_path)


# 将已经完成解析和布局的流程图渲染为文件，并保存相关数据。
def render_and_save_flowchart(
    spec: FlowchartSpec,
    layouted: LayoutedFlowchart,
    output_format: OutputFormat = OutputFormat.DRAWIO,
) -> FlowchartStatus:
    # 获取输出格式对应的 Renderer，防止函数被直接调用时传入无效格式。。
    renderer = RENDERERS.get(output_format)
    if renderer is None:
        raise UnsupportedOutputFormatError(f"unsupported output format: {output_format}")

    flowchart_id = generate_flowchart_id()
    output_dir = create_flowchart_output_dir(flowchart_id)
    output_path = build_output_path(output_dir, output_format)
    save_flowchart_artifacts(output_dir, spec, layouted)

    renderer.render(layouted, output_path)

    return save_flowchart_metadata(
        flowchart_id=flowchart_id,
        title=spec.title,
        output_format=output_format,
        file_path=output_path,
        nodes_count=len(spec.nodes),
        edges_count=len(spec.edges),
    )


# 将用户文字解析成流程图，完成自动布局、文件渲染和结果保存。
def generate_flowchart_from_text(
    text: str,
    output_format: OutputFormat = OutputFormat.DRAWIO,
) -> FlowchartStatus:
    validate_output_format(output_format)
    spec = parse_flowchart_from_text(text)
    layouted = layout_flowchart(spec)
    return render_and_save_flowchart(spec, layouted, output_format)


# 从清晰流程图图片识别原图结构和布局，再生成目标文件。
def generate_flowchart_from_image(
    image_bytes: bytes,
    output_format: OutputFormat = OutputFormat.DRAWIO,
) -> FlowchartStatus:
    validate_output_format(output_format)
    spec, layouted = parse_flowchart_from_image(image_bytes)
    return render_and_save_flowchart(spec, layouted, output_format)
