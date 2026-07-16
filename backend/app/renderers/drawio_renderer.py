from pathlib import Path
from xml.etree import ElementTree as ET

from ..models import FlowchartNodeType, LayoutNode, LayoutPoint, LayoutedFlowchart


NODE_STYLES = {
    FlowchartNodeType.START: (
        "rounded=1;whiteSpace=wrap;html=1;fillColor=#d5e8d4;"
        "strokeColor=#82b366;fontSize=14;"
    ),
    FlowchartNodeType.END: (
        "rounded=1;whiteSpace=wrap;html=1;fillColor=#f8cecc;"
        "strokeColor=#b85450;fontSize=14;"
    ),
    FlowchartNodeType.PROCESS: (
        "rounded=0;whiteSpace=wrap;html=1;fillColor=#dae8fc;"
        "strokeColor=#6c8ebf;fontSize=14;"
    ),
    FlowchartNodeType.DECISION: (
        "rhombus;whiteSpace=wrap;html=1;fillColor=#fff2cc;"
        "strokeColor=#d6b656;fontSize=14;"
    ),
}

EDGE_STYLE = (
    "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;"
    "jettySize=auto;html=1;endArrow=block;endFill=1;"
    "strokeColor=#666666;fontSize=12;"
)


# 在节点类型默认样式上覆盖图片识别到的可选颜色。
def build_node_style(node: LayoutNode) -> str:
    style = NODE_STYLES[node.type]
    if node.fill_color:
        style += f"fillColor={node.fill_color};"
    if node.stroke_color:
        style += f"strokeColor={node.stroke_color};"
    return style


# 在默认连线样式上覆盖图片识别到的可选线条颜色。
def build_edge_style(stroke_color: str | None) -> str:
    if stroke_color:
        return EDGE_STYLE + f"strokeColor={stroke_color};"
    return EDGE_STYLE


# 创建 draw.io XML 中的 mxCell 元素。
def make_cell(
    parent: ET.Element,
    cell_id: str,
    value: str = "",
    style: str = "",
    vertex: bool = False,
    edge: bool = False,
    source: str | None = None,
    target: str | None = None,
) -> ET.Element:
    attributes = {
        "id": cell_id,
        "value": value,
        "style": style,
        "parent": "1",
    }
    if vertex:
        attributes["vertex"] = "1"
    if edge:
        attributes["edge"] = "1"
    if source is not None:
        attributes["source"] = source
    if target is not None:
        attributes["target"] = target

    return ET.SubElement(parent, "mxCell", attributes)


# 给节点或连线添加几何信息。
def add_geometry(
    cell: ET.Element,
    x: float | None = None,
    y: float | None = None,
    width: float | None = None,
    height: float | None = None,
    relative: bool = False,
    points: list[LayoutPoint] | None = None,
) -> None:
    attributes: dict[str, str] = {"as": "geometry"}
    if relative:
        attributes["relative"] = "1"
    if x is not None:
        attributes["x"] = str(round(x, 2))
    if y is not None:
        attributes["y"] = str(round(y, 2))
    if width is not None:
        attributes["width"] = str(round(width, 2))
    if height is not None:
        attributes["height"] = str(round(height, 2))

    geometry = ET.SubElement(cell, "mxGeometry", attributes)
    if points:
        points_array = ET.SubElement(geometry, "Array", {"as": "points"})
        for point in points:
            ET.SubElement(
                points_array,
                "mxPoint",
                {"x": str(round(point.x, 2)), "y": str(round(point.y, 2))},
            )


# 将一个布局节点写入 draw.io XML。
def add_node(parent: ET.Element, node: LayoutNode) -> None:
    cell = make_cell(
        parent=parent,
        cell_id=node.id,
        value=node.text,
        style=build_node_style(node),
        vertex=True,
    )
    add_geometry(
        cell,
        x=node.x,
        y=node.y,
        width=node.width,
        height=node.height,
    )


# 将一条流程图连线写入 draw.io XML。
def add_edge(
    parent: ET.Element,
    edge_id: str,
    source: str,
    target: str,
    label: str | None = None,
    points: list[LayoutPoint] | None = None,
    stroke_color: str | None = None,
) -> None:
    cell = make_cell(
        parent=parent,
        cell_id=edge_id,
        value=label or "",
        style=build_edge_style(stroke_color),
        edge=True,
        source=source,
        target=target,
    )
    add_geometry(cell, relative=True, points=points)


# 构建完整的 draw.io XML 文档。
def build_drawio_xml(flowchart: LayoutedFlowchart) -> ET.ElementTree:
    mxfile = ET.Element(
        "mxfile",
        {
            "host": "app.diagrams.net",
            "type": "device",
        },
    )
    diagram = ET.SubElement(mxfile, "diagram", {"name": flowchart.title})
    graph_model = ET.SubElement(
        diagram,
        "mxGraphModel",
        {
            "dx": "1200",
            "dy": "800",
            "grid": "1",
            "gridSize": "10",
            "guides": "1",
            "tooltips": "1",
            "connect": "1",
            "arrows": "1",
            "fold": "1",
            "page": "1",
            "pageScale": "1",
            "pageWidth": "850",
            "pageHeight": "1100",
            "math": "0",
            "shadow": "0",
        },
    )
    root = ET.SubElement(graph_model, "root")
    ET.SubElement(root, "mxCell", {"id": "0"})
    ET.SubElement(root, "mxCell", {"id": "1", "parent": "0"})

    # draw.io 要求节点和边都挂在 mxGraphModel/root 下面。
    for node in flowchart.nodes:
        add_node(root, node)

    for index, edge in enumerate(flowchart.edges, start=1):
        add_edge(
            parent=root,
            edge_id=f"edge_{index}_{edge.source}_{edge.target}",
            source=edge.source,
            target=edge.target,
            label=edge.label,
            points=edge.points,
            stroke_color=edge.stroke_color,
        )

    return ET.ElementTree(mxfile)


# 将布局后的流程图写入 .drawio 文件。
def render_drawio(flowchart: LayoutedFlowchart, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tree = build_drawio_xml(flowchart)
    ET.indent(tree, space="  ")
    tree.write(
        output_path,
        encoding="utf-8",
        xml_declaration=True,
    )
    return output_path
