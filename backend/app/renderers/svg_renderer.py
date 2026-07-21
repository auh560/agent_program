import math
from pathlib import Path
from xml.etree import ElementTree as ET

from ..models import FlowchartNodeType, LayoutEdge, LayoutNode, LayoutPoint, LayoutedFlowchart


SVG_NAMESPACE = "http://www.w3.org/2000/svg"
CANVAS_PADDING = 60
TITLE_HEIGHT = 70
DEFAULT_EDGE_COLOR = "#5f6b63"

ET.register_namespace("", SVG_NAMESPACE)

NODE_COLORS = {
    FlowchartNodeType.START: ("#d5e8d4", "#82b366"),
    FlowchartNodeType.END: ("#f8cecc", "#b85450"),
    FlowchartNodeType.PROCESS: ("#dae8fc", "#6c8ebf"),
    FlowchartNodeType.DECISION: ("#fff2cc", "#d6b656"),
}


def svg_element(tag: str, attributes: dict[str, str] | None = None) -> ET.Element:
    """创建带 SVG 命名空间的元素。"""
    return ET.Element(f"{{{SVG_NAMESPACE}}}{tag}", attributes or {})


def svg_sub_element(
    parent: ET.Element,
    tag: str,
    attributes: dict[str, str] | None = None,
) -> ET.Element:
    """创建带 SVG 命名空间的子元素。"""
    return ET.SubElement(parent, f"{{{SVG_NAMESPACE}}}{tag}", attributes or {})


def format_number(value: float) -> str:
    """压缩 SVG 数字，同时保留足够的坐标精度。"""
    return f"{value:.2f}".rstrip("0").rstrip(".")


def node_center(node: LayoutNode) -> LayoutPoint:
    """计算节点中心点。"""
    return LayoutPoint(
        x=node.x + node.width / 2,
        y=node.y + node.height / 2,
    )


def node_anchor(node: LayoutNode, toward: LayoutPoint) -> LayoutPoint:
    """计算从节点中心朝目标方向离开矩形边界的位置。"""
    center = node_center(node)
    delta_x = toward.x - center.x
    delta_y = toward.y - center.y

    if abs(delta_x) >= abs(delta_y):
        return LayoutPoint(
            x=node.x + node.width if delta_x >= 0 else node.x,
            y=center.y,
        )
    return LayoutPoint(
        x=center.x,
        y=node.y + node.height if delta_y >= 0 else node.y,
    )


def build_edge_points(
    edge: LayoutEdge,
    node_by_id: dict[str, LayoutNode],
) -> list[LayoutPoint]:
    """把布局途经点补全为包含节点边界起终点的折线路径。"""
    source = node_by_id[edge.source]
    target = node_by_id[edge.target]
    source_center = node_center(source)
    target_center = node_center(target)
    first_target = edge.points[0] if edge.points else target_center
    last_source = edge.points[-1] if edge.points else source_center

    return [
        node_anchor(source, first_target),
        *edge.points,
        node_anchor(target, last_source),
    ]


def polyline_midpoint(points: list[LayoutPoint]) -> LayoutPoint:
    """按折线真实长度计算中点，供连线标签定位。"""
    segments: list[tuple[LayoutPoint, LayoutPoint, float]] = []
    total_length = 0.0
    for start, end in zip(points, points[1:]):
        length = math.hypot(end.x - start.x, end.y - start.y)
        segments.append((start, end, length))
        total_length += length

    if total_length == 0:
        return points[0]

    target_length = total_length / 2
    traversed = 0.0
    for start, end, length in segments:
        if traversed + length >= target_length:
            ratio = (target_length - traversed) / length if length else 0
            return LayoutPoint(
                x=start.x + (end.x - start.x) * ratio,
                y=start.y + (end.y - start.y) * ratio,
            )
        traversed += length

    return points[-1]


def add_definitions(root: ET.Element) -> None:
    """定义所有连线共用的箭头标记和阴影。"""
    definitions = svg_sub_element(root, "defs")
    marker = svg_sub_element(
        definitions,
        "marker",
        {
            "id": "arrowhead",
            "markerWidth": "10",
            "markerHeight": "8",
            "refX": "9",
            "refY": "4",
            "orient": "auto",
            "markerUnits": "strokeWidth",
        },
    )
    svg_sub_element(
        marker,
        "path",
        {
            "d": "M 0 0 L 10 4 L 0 8 z",
            "fill": DEFAULT_EDGE_COLOR,
        },
    )

    shadow = svg_sub_element(
        definitions,
        "filter",
        {
            "id": "node-shadow",
            "x": "-20%",
            "y": "-20%",
            "width": "140%",
            "height": "140%",
        },
    )
    svg_sub_element(
        shadow,
        "feDropShadow",
        {
            "dx": "0",
            "dy": "2",
            "stdDeviation": "2",
            "flood-color": "#000000",
            "flood-opacity": "0.14",
        },
    )


def add_edge(
    parent: ET.Element,
    edge: LayoutEdge,
    node_by_id: dict[str, LayoutNode],
) -> None:
    """绘制一条带箭头的正交折线及其可选标签。"""
    points = build_edge_points(edge, node_by_id)
    stroke_color = edge.stroke_color or DEFAULT_EDGE_COLOR
    svg_sub_element(
        parent,
        "polyline",
        {
            "points": " ".join(
                f"{format_number(point.x)},{format_number(point.y)}"
                for point in points
            ),
            "fill": "none",
            "stroke": stroke_color,
            "stroke-width": "2",
            "stroke-linejoin": "round",
            "stroke-linecap": "round",
            "marker-end": "url(#arrowhead)",
        },
    )

    if edge.label:
        midpoint = polyline_midpoint(points)
        label = svg_sub_element(
            parent,
            "text",
            {
                "x": format_number(midpoint.x),
                "y": format_number(midpoint.y - 7),
                "text-anchor": "middle",
                "font-size": "13",
                "fill": "#24322b",
                "stroke": "#ffffff",
                "stroke-width": "4",
                "paint-order": "stroke",
            },
        )
        label.text = edge.label


def add_wrapped_text(parent: ET.Element, node: LayoutNode) -> None:
    """按字符数近似换行，使中文和英文节点文字都能保持可读。"""
    max_chars = max(6, int(node.width / 15))
    words = list(node.text)
    lines = [
        "".join(words[index : index + max_chars])
        for index in range(0, len(words), max_chars)
    ] or [""]
    line_height = 19
    start_y = node.y + node.height / 2 - (len(lines) - 1) * line_height / 2

    text = svg_sub_element(
        parent,
        "text",
        {
            "x": format_number(node.x + node.width / 2),
            "y": format_number(start_y),
            "text-anchor": "middle",
            "dominant-baseline": "middle",
            "font-size": "14",
            "fill": "#1f2d26",
        },
    )
    for index, line in enumerate(lines):
        span = svg_sub_element(
            text,
            "tspan",
            {
                "x": format_number(node.x + node.width / 2),
                "dy": "0" if index == 0 else str(line_height),
            },
        )
        span.text = line


def add_node(parent: ET.Element, node: LayoutNode) -> None:
    """按照流程节点类型绘制圆角矩形、矩形或菱形。"""
    default_fill, default_stroke = NODE_COLORS[node.type]
    fill_color = node.fill_color or default_fill
    stroke_color = node.stroke_color or default_stroke
    common_attributes = {
        "fill": fill_color,
        "stroke": stroke_color,
        "stroke-width": "2",
        "filter": "url(#node-shadow)",
    }

    if node.type == FlowchartNodeType.DECISION:
        center = node_center(node)
        points = (
            f"{format_number(center.x)},{format_number(node.y)} "
            f"{format_number(node.x + node.width)},{format_number(center.y)} "
            f"{format_number(center.x)},{format_number(node.y + node.height)} "
            f"{format_number(node.x)},{format_number(center.y)}"
        )
        svg_sub_element(parent, "polygon", {**common_attributes, "points": points})
    else:
        corner_radius = "14" if node.type in {
            FlowchartNodeType.START,
            FlowchartNodeType.END,
        } else "2"
        svg_sub_element(
            parent,
            "rect",
            {
                **common_attributes,
                "x": format_number(node.x),
                "y": format_number(node.y),
                "width": format_number(node.width),
                "height": format_number(node.height),
                "rx": corner_radius,
            },
        )

    add_wrapped_text(parent, node)


def calculate_canvas(flowchart: LayoutedFlowchart) -> tuple[float, float, float, float]:
    """根据节点和途经点计算完整 SVG 画布边界。"""
    x_values: list[float] = []
    y_values: list[float] = []
    for node in flowchart.nodes:
        x_values.extend((node.x, node.x + node.width))
        y_values.extend((node.y, node.y + node.height))
    for edge in flowchart.edges:
        x_values.extend(point.x for point in edge.points)
        y_values.extend(point.y for point in edge.points)

    min_x = min(x_values, default=0) - CANVAS_PADDING
    min_y = min(y_values, default=0) - CANVAS_PADDING - TITLE_HEIGHT
    max_x = max(x_values, default=800) + CANVAS_PADDING
    max_y = max(y_values, default=600) + CANVAS_PADDING
    return min_x, min_y, max_x - min_x, max_y - min_y


def build_svg(flowchart: LayoutedFlowchart) -> ET.ElementTree:
    """构建可直接嵌入网页的完整 SVG 文档。"""
    min_x, min_y, width, height = calculate_canvas(flowchart)
    root = svg_element(
        "svg",
        {
            "viewBox": " ".join(
                format_number(value) for value in (min_x, min_y, width, height)
            ),
            "width": format_number(width),
            "height": format_number(height),
            "role": "img",
            "aria-label": flowchart.title,
        },
    )
    add_definitions(root)

    background = svg_sub_element(
        root,
        "rect",
        {
            "x": format_number(min_x),
            "y": format_number(min_y),
            "width": format_number(width),
            "height": format_number(height),
            "fill": "#ffffff",
        },
    )
    background.set("pointer-events", "none")

    title = svg_sub_element(
        root,
        "text",
        {
            "x": format_number(min_x + width / 2),
            "y": format_number(min_y + 42),
            "text-anchor": "middle",
            "font-size": "24",
            "font-weight": "700",
            "fill": "#17231d",
        },
    )
    title.text = flowchart.title

    node_by_id = {node.id: node for node in flowchart.nodes}
    edge_group = svg_sub_element(root, "g", {"aria-label": "流程连线"})
    for edge in flowchart.edges:
        add_edge(edge_group, edge, node_by_id)

    node_group = svg_sub_element(root, "g", {"aria-label": "流程节点"})
    for node in flowchart.nodes:
        add_node(node_group, node)

    return ET.ElementTree(root)


def render_svg_to_string(flowchart: LayoutedFlowchart) -> str:
    """把布局结果序列化为 SVG 字符串，供版本存储和接口响应使用。"""
    tree = build_svg(flowchart)
    ET.indent(tree, space="  ")
    return ET.tostring(
        tree.getroot(),
        encoding="unicode",
        xml_declaration=True,
    )


def render_svg(flowchart: LayoutedFlowchart, output_path: Path) -> Path:
    """把布局结果写入 SVG 文件。"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_svg_to_string(flowchart), encoding="utf-8")
    return output_path
