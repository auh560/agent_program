from collections import defaultdict, deque

from .models import FlowchartSpec, LayoutEdge, LayoutNode, LayoutedFlowchart


HORIZONTAL_SPACING = 240
VERTICAL_SPACING = 140
DEFAULT_NODE_WIDTH = 170
DEFAULT_NODE_HEIGHT = 72
CANVAS_CENTER_X = 400
CANVAS_TOP_Y = 80


# 构建邻接表和入度表，用于后续计算节点层级。
def build_graph(spec: FlowchartSpec) -> tuple[dict[str, list[str]], dict[str, int]]:
    adjacency: dict[str, list[str]] = defaultdict(list)
    indegree = {node.id: 0 for node in spec.nodes}

    for edge in spec.edges:
        adjacency[edge.source].append(edge.target)
        indegree[edge.target] += 1

    return adjacency, indegree


# 使用拓扑排序思想，为每个节点计算从上到下的层级。
def calculate_node_layers(spec: FlowchartSpec) -> dict[str, int]:
    adjacency, indegree = build_graph(spec)
    queue = deque(node_id for node_id, count in indegree.items() if count == 0)
    layers = {node_id: 0 for node_id in queue}

    while queue:
        current = queue.popleft()
        current_layer = layers[current]

        for target in adjacency[current]:
            # 多个前置节点指向同一节点时，取更靠后的层级。
            layers[target] = max(layers.get(target, 0), current_layer + 1)
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)

    # 对孤立节点或环形结构中的节点做兜底分层，避免后续布局缺坐标。
    next_layer = max(layers.values(), default=-1) + 1
    for node in spec.nodes:
        if node.id not in layers:
            layers[node.id] = next_layer
            next_layer += 1

    return layers


# 按层级把节点分组，方便同一层横向排列。
def group_nodes_by_layer(spec: FlowchartSpec, layers: dict[str, int]) -> dict[int, list[str]]:
    grouped_nodes: dict[int, list[str]] = defaultdict(list)
    for node in spec.nodes:
        grouped_nodes[layers[node.id]].append(node.id)

    return dict(sorted(grouped_nodes.items()))


# 根据层级和同层顺序计算每个节点的画布坐标。
def calculate_positions(spec: FlowchartSpec) -> dict[str, tuple[float, float]]:
    layers = calculate_node_layers(spec)
    grouped_nodes = group_nodes_by_layer(spec, layers)

    positions: dict[str, tuple[float, float]] = {}
    for layer, node_ids in grouped_nodes.items():
        row_width = (len(node_ids) - 1) * HORIZONTAL_SPACING
        start_x = CANVAS_CENTER_X - row_width / 2
        y = CANVAS_TOP_Y + layer * VERTICAL_SPACING

        for index, node_id in enumerate(node_ids):
            x = start_x + index * HORIZONTAL_SPACING
            positions[node_id] = (x, y)

    return positions


# 将逻辑流程图转换成带坐标的布局流程图。
def layout_flowchart(spec: FlowchartSpec) -> LayoutedFlowchart:
    positions = calculate_positions(spec)

    layout_nodes = [
        LayoutNode(
            id=node.id,
            type=node.type,
            text=node.text,
            x=positions[node.id][0],
            y=positions[node.id][1],
            width=DEFAULT_NODE_WIDTH,
            height=DEFAULT_NODE_HEIGHT,
        )
        for node in spec.nodes
    ]
    layout_edges = [
        LayoutEdge(
            source=edge.source,
            target=edge.target,
            label=edge.label,
        )
        for edge in spec.edges
    ]

    return LayoutedFlowchart(
        title=spec.title,
        nodes=layout_nodes,
        edges=layout_edges,
    )
