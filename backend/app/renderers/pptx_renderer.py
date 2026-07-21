from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

from ..models import FlowchartNodeType, LayoutEdge, LayoutNode, LayoutedFlowchart


LANDSCAPE_SIZE = (13.333, 7.5)
PORTRAIT_SIZE = (7.5, 13.333)
SLIDE_MARGIN = 0.55
TITLE_HEIGHT = 0.55
CONTENT_TOP = 1.0

NODE_COLORS = {
    FlowchartNodeType.START: ("D5E8D4", "82B366"),
    FlowchartNodeType.END: ("F8CECC", "B85450"),
    FlowchartNodeType.PROCESS: ("DAE8FC", "6C8EBF"),
    FlowchartNodeType.DECISION: ("FFF2CC", "D6B656"),
}

NODE_SHAPES = {
    FlowchartNodeType.START: MSO_SHAPE.ROUNDED_RECTANGLE,
    FlowchartNodeType.END: MSO_SHAPE.ROUNDED_RECTANGLE,
    FlowchartNodeType.PROCESS: MSO_SHAPE.RECTANGLE,
    FlowchartNodeType.DECISION: MSO_SHAPE.DIAMOND,
}


# 将可选的 #RRGGBB 颜色转换成 python-pptx 使用的格式。
def resolve_color(value: str | None, fallback: str) -> RGBColor:
    return RGBColor.from_string((value or fallback).lstrip("#"))


@dataclass(frozen=True)
class SlideTransform:
    scale: float
    offset_x: float
    offset_y: float

    # 将布局横坐标转换成幻灯片英寸坐标。
    def x(self, value: float) -> float:
        return self.offset_x + value * self.scale

    # 将布局纵坐标转换成幻灯片英寸坐标。
    def y(self, value: float) -> float:
        return self.offset_y + value * self.scale


# 计算包含节点和连线路径点的完整布局边界。
def calculate_bounds(flowchart: LayoutedFlowchart) -> tuple[float, float, float, float]:
    x_values = [coordinate for node in flowchart.nodes for coordinate in (node.x, node.x + node.width)]
    y_values = [coordinate for node in flowchart.nodes for coordinate in (node.y, node.y + node.height)]

    for edge in flowchart.edges:
        x_values.extend(point.x for point in edge.points)
        y_values.extend(point.y for point in edge.points)

    return min(x_values), min(y_values), max(x_values), max(y_values)


# 根据流程图宽高自动选择横版或竖版，并计算等比例缩放参数。
def calculate_slide_transform(
    flowchart: LayoutedFlowchart,
) -> tuple[tuple[float, float], SlideTransform]:
    min_x, min_y, max_x, max_y = calculate_bounds(flowchart)
    content_width = max(max_x - min_x, 1)
    content_height = max(max_y - min_y, 1)
    slide_size = PORTRAIT_SIZE if content_height > content_width * 1.2 else LANDSCAPE_SIZE
    slide_width, slide_height = slide_size

    available_width = slide_width - 2 * SLIDE_MARGIN
    available_height = slide_height - CONTENT_TOP - SLIDE_MARGIN
    scale = min(available_width / content_width, available_height / content_height)
    rendered_width = content_width * scale
    rendered_height = content_height * scale
    offset_x = (slide_width - rendered_width) / 2 - min_x * scale
    offset_y = CONTENT_TOP + (available_height - rendered_height) / 2 - min_y * scale

    return slide_size, SlideTransform(scale=scale, offset_x=offset_x, offset_y=offset_y)


# 根据目标位置选择节点边缘上的连接锚点。
def calculate_anchor(node: LayoutNode, target_x: float, target_y: float) -> tuple[float, float]:
    center_x = node.x + node.width / 2
    center_y = node.y + node.height / 2
    horizontal_distance = target_x - center_x
    vertical_distance = target_y - center_y

    if abs(horizontal_distance) > abs(vertical_distance):
        return (node.x + node.width, center_y) if horizontal_distance > 0 else (node.x, center_y)
    return (center_x, node.y + node.height) if vertical_distance > 0 else (center_x, node.y)


# 根据节点边缘锚点选择 PowerPoint 连接点编号：上、左、下、右。
def calculate_connection_index(node: LayoutNode, anchor: tuple[float, float]) -> int:
    x, y = anchor
    if abs(y - node.y) < 0.001:
        return 0
    if abs(x - node.x) < 0.001:
        return 1
    if abs(y - (node.y + node.height)) < 0.001:
        return 2
    return 3


# 给连接线末端添加 PowerPoint 箭头。
def add_arrowhead(connector) -> None:
    line = connector._element.spPr.get_or_add_ln()
    tail_end = OxmlElement("a:tailEnd")
    tail_end.set("type", "triangle")
    line.append(tail_end)


# 根据起止连接点方向选择肘形连接符段数，保证箭头垂直进入目标顶部。
def configure_elbow_geometry(
    connector,
    source_connection_index: int,
    target_connection_index: int,
) -> None:
    source_is_vertical = source_connection_index in {0, 2}
    target_is_vertical = target_connection_index in {0, 2}
    if source_is_vertical != target_is_vertical:
        connector._element.spPr.prstGeom.set("prst", "bentConnector2")


# 把连接线移动到节点下层，避免线条覆盖形状文字。
def move_connector_behind_nodes(slide, connector) -> None:
    shape_tree = slide.shapes._spTree
    shape_tree.remove(connector._element)
    shape_tree.insert(2, connector._element)


# 将分支标签放在路径起始线段旁边，避免文字遮挡连接线。
def calculate_label_position(points: list[tuple[float, float]]) -> tuple[float, float]:
    for start, end in zip(points, points[1:]):
        delta_x = end[0] - start[0]
        delta_y = end[1] - start[1]
        if abs(delta_x) + abs(delta_y) < 0.01:
            continue

        midpoint_x = (start[0] + end[0]) / 2
        midpoint_y = (start[1] + end[1]) / 2
        if abs(delta_x) >= abs(delta_y):
            return midpoint_x, midpoint_y - 0.18
        return midpoint_x + 0.18, midpoint_y

    return points[0]


# 将所有连接线写入幻灯片，并确保它们位于节点下层。
def add_edges(
    slide,
    flowchart: LayoutedFlowchart,
    transform: SlideTransform,
    node_shapes: dict[str, Any],
) -> None:
    node_by_id = {node.id: node for node in flowchart.nodes}

    for edge in flowchart.edges:
        source = node_by_id[edge.source]
        target = node_by_id[edge.target]
        source_center = (source.x + source.width / 2, source.y + source.height / 2)
        target_center = (target.x + target.width / 2, target.y + target.height / 2)
        if edge.points:
            source_anchor = calculate_anchor(source, edge.points[0].x, edge.points[0].y)
            target_anchor = calculate_anchor(target, edge.points[-1].x, edge.points[-1].y)
            logical_path = [
                source_anchor,
                *((point.x, point.y) for point in edge.points),
                target_anchor,
            ]
            logical_path = [
                point
                for index, point in enumerate(logical_path)
                if index == 0 or point != logical_path[index - 1]
            ]
            transformed_path = [(transform.x(x), transform.y(y)) for x, y in logical_path]
        else:
            source_anchor = calculate_anchor(source, *target_center)
            target_anchor = calculate_anchor(target, *source_center)
            transformed_path = [
                (transform.x(source_anchor[0]), transform.y(source_anchor[1])),
                (transform.x(target_anchor[0]), transform.y(target_anchor[1])),
            ]

        if edge.points:
            # 带途经点的边使用原生肘形连接符，并由布局路径决定两端连接方向。
            connector_type = MSO_CONNECTOR.ELBOW
            requires_snap = False
        else:
            # 同行或同列节点使用直线连接符，避免肘形连接符产生轻微偏斜。
            alignment_tolerance = 0.08
            delta_x = abs(transformed_path[0][0] - transformed_path[-1][0])
            delta_y = abs(transformed_path[0][1] - transformed_path[-1][1])
            is_nearly_vertical = delta_x < alignment_tolerance
            is_nearly_horizontal = delta_y < alignment_tolerance
            is_aligned = is_nearly_vertical or is_nearly_horizontal
            requires_snap = (
                (is_nearly_vertical and delta_x >= 0.001)
                or (is_nearly_horizontal and delta_y >= 0.001)
            )

            # 图片识别坐标允许少量误差；接近同一行或同一列时吸附成严格直线。
            if is_nearly_vertical:
                snapped_x = (transformed_path[0][0] + transformed_path[-1][0]) / 2
                transformed_path = [
                    (snapped_x, transformed_path[0][1]),
                    (snapped_x, transformed_path[-1][1]),
                ]
            elif is_nearly_horizontal:
                snapped_y = (transformed_path[0][1] + transformed_path[-1][1]) / 2
                transformed_path = [
                    (transformed_path[0][0], snapped_y),
                    (transformed_path[-1][0], snapped_y),
                ]

            connector_type = MSO_CONNECTOR.STRAIGHT if is_aligned else MSO_CONNECTOR.ELBOW

        connector = slide.shapes.add_connector(
            connector_type,
            Inches(transformed_path[0][0]),
            Inches(transformed_path[0][1]),
            Inches(transformed_path[-1][0]),
            Inches(transformed_path[-1][1]),
        )
        connector.line.color.rgb = resolve_color(edge.stroke_color, "66736B")
        connector.line.width = Pt(1.5)
        # 吸附后的直线保持精确水平或垂直；其他连接符绑定到节点连接点。
        if not requires_snap:
            source_connection_index = calculate_connection_index(source, source_anchor)
            target_connection_index = calculate_connection_index(target, target_anchor)
            connector.begin_connect(node_shapes[edge.source], source_connection_index)
            connector.end_connect(node_shapes[edge.target], target_connection_index)
            if connector_type == MSO_CONNECTOR.ELBOW:
                configure_elbow_geometry(
                    connector,
                    source_connection_index,
                    target_connection_index,
                )
        add_arrowhead(connector)
        move_connector_behind_nodes(slide, connector)

        if edge.label:
            label_x, label_y = calculate_label_position(transformed_path)
            text_box = slide.shapes.add_textbox(
                Inches(label_x - 0.22),
                Inches(label_y - 0.12),
                Inches(0.44),
                Inches(0.24),
            )
            text_box.fill.background()
            text_box.line.fill.background()
            text_frame = text_box.text_frame
            text_frame.margin_left = 0
            text_frame.margin_right = 0
            text_frame.margin_top = 0
            text_frame.margin_bottom = 0
            text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
            paragraph = text_frame.paragraphs[0]
            paragraph.text = edge.label
            paragraph.alignment = PP_ALIGN.CENTER
            paragraph.font.size = Pt(10)
            paragraph.font.color.rgb = RGBColor.from_string("39443E")


# 将所有流程节点写成可编辑的 PowerPoint 原生形状。
def add_nodes(
    slide,
    flowchart: LayoutedFlowchart,
    transform: SlideTransform,
) -> dict[str, Any]:
    node_shapes: dict[str, Any] = {}
    for node in flowchart.nodes:
        shape = slide.shapes.add_shape(
            NODE_SHAPES[node.type],
            Inches(transform.x(node.x)),
            Inches(transform.y(node.y)),
            Inches(node.width * transform.scale),
            Inches(node.height * transform.scale),
        )
        fill_color, line_color = NODE_COLORS[node.type]
        shape.fill.solid()
        shape.fill.fore_color.rgb = resolve_color(node.fill_color, fill_color)
        shape.line.color.rgb = resolve_color(node.stroke_color, line_color)
        shape.line.width = Pt(1.25)

        text_frame = shape.text_frame
        text_frame.clear()
        text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        text_frame.margin_left = Pt(5)
        text_frame.margin_right = Pt(5)
        text_frame.margin_top = Pt(3)
        text_frame.margin_bottom = Pt(3)
        paragraph = text_frame.paragraphs[0]
        paragraph.text = node.text
        paragraph.alignment = PP_ALIGN.CENTER
        paragraph.font.size = Pt(12)
        paragraph.font.color.rgb = RGBColor.from_string("24312A")
        node_shapes[node.id] = shape

    return node_shapes


# 生成由原生形状和连接线组成的可编辑 PPTX 文件。
def render_pptx(flowchart: LayoutedFlowchart, output_path: Path) -> Path:
    presentation = Presentation()
    slide_size, transform = calculate_slide_transform(flowchart)
    presentation.slide_width = Inches(slide_size[0])
    presentation.slide_height = Inches(slide_size[1])
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])

    title_box = slide.shapes.add_textbox(
        Inches(SLIDE_MARGIN),
        Inches(0.25),
        Inches(slide_size[0] - 2 * SLIDE_MARGIN),
        Inches(TITLE_HEIGHT),
    )
    title_paragraph = title_box.text_frame.paragraphs[0]
    title_paragraph.text = flowchart.title
    title_paragraph.alignment = PP_ALIGN.CENTER
    title_paragraph.font.size = Pt(24)
    title_paragraph.font.bold = True
    title_paragraph.font.color.rgb = RGBColor.from_string("17231D")

    node_shapes = add_nodes(slide, flowchart, transform)
    add_edges(slide, flowchart, transform, node_shapes)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    presentation.save(output_path)
    return output_path
