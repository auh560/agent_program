from collections import defaultdict, deque

from .models import FlowchartSpec, LayoutEdge, LayoutNode, LayoutPoint, LayoutedFlowchart


HORIZONTAL_SPACING = 240
VERTICAL_SPACING = 140
DEFAULT_NODE_WIDTH = 170
DEFAULT_NODE_HEIGHT = 72
CANVAS_CENTER_X = 400
CANVAS_TOP_Y = 80
EDGE_LANE_MARGIN = 80
EDGE_LANE_SPACING = 50
EDGE_VERTICAL_CLEARANCE = 28


# 构建邻接表和入度表，用于后续计算节点层级。
def build_graph(spec: FlowchartSpec) -> tuple[dict[str, list[str]], dict[str, int]]:
    adjacency: dict[str, list[str]] = defaultdict(list)
    indegree = {node.id: 0 for node in spec.nodes}

    for edge in spec.edges:
        adjacency[edge.source].append(edge.target)
        indegree[edge.target] += 1

    return adjacency, indegree


# 使用深度优先搜索找出环中指向当前搜索路径的回边。
def find_back_edges(spec: FlowchartSpec) -> set[tuple[str, str]]:
    adjacency: dict[str, list[str]] = defaultdict(list)
    for edge in spec.edges:
        adjacency[edge.source].append(edge.target)

    states = {node.id: 0 for node in spec.nodes}
    back_edges: set[tuple[str, str]] = set()

    def visit(node_id: str) -> None:
        states[node_id] = 1
        for target in adjacency[node_id]:
            if states[target] == 0:
                visit(target)
            elif states[target] == 1:
                back_edges.add((node_id, target))
        states[node_id] = 2

    for node in spec.nodes:
        if states[node.id] == 0:
            visit(node.id)

    return back_edges


# 使用拓扑排序思想，为每个节点计算从上到下的层级。
def calculate_node_layers(spec: FlowchartSpec) -> dict[str, int]:
    back_edges = find_back_edges(spec)
    adjacency: dict[str, list[str]] = defaultdict(list)
    indegree = {node.id: 0 for node in spec.nodes}
    for edge in spec.edges:
        if (edge.source, edge.target) in back_edges:
            continue
        adjacency[edge.source].append(edge.target)
        indegree[edge.target] += 1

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
    original_order = {node.id: index for index, node in enumerate(spec.nodes)}
    back_edges = find_back_edges(spec)
    predecessors: dict[str, list[str]] = defaultdict(list)
    for edge in spec.edges:
        if (edge.source, edge.target) not in back_edges:
            predecessors[edge.target].append(edge.source)

    for node in spec.nodes:
        grouped_nodes[layers[node.id]].append(node.id)

    horizontal_order: dict[str, int] = {}
    ordered_groups: dict[int, list[str]] = {}
    for layer, node_ids in sorted(grouped_nodes.items()):
        def order_key(node_id: str) -> tuple[float, int]:
            parent_orders = [
                horizontal_order[parent]
                for parent in predecessors[node_id]
                if parent in horizontal_order
            ]
            inherited_order = (
                sum(parent_orders) / len(parent_orders)
                if parent_orders
                else float(original_order[node_id])
            )
            return inherited_order, original_order[node_id]

        ordered_node_ids = sorted(node_ids, key=order_key)
        ordered_groups[layer] = ordered_node_ids
        horizontal_order.update(
            {node_id: index for index, node_id in enumerate(ordered_node_ids)}
        )

    return ordered_groups


# 根据层级和同层顺序计算每个节点的画布坐标。
def calculate_positions(
    spec: FlowchartSpec,
    layers: dict[str, int] | None = None,
) -> dict[str, tuple[float, float]]:
    if layers is None:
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


# 为跨越多层的连线分配画布外侧通道，避免穿过中间节点。
def calculate_edge_waypoints(
    spec: FlowchartSpec,
    layout_nodes: list[LayoutNode],
    layers: dict[str, int],
) -> dict[tuple[str, str], list[LayoutPoint]]:
    node_by_id = {node.id: node for node in layout_nodes}
    left_boundary = min(node.x for node in layout_nodes)
    right_boundary = max(node.x + node.width for node in layout_nodes)
    left_lane_count = 0
    right_lane_count = 0
    target_lane_usage: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    waypoints: dict[tuple[str, str], list[LayoutPoint]] = {}

    for edge in spec.edges:
        layer_span = layers[edge.target] - layers[edge.source]
        source = node_by_id[edge.source]
        target = node_by_id[edge.target]
        source_center_x = source.x + source.width / 2
        source_center_y = source.y + source.height / 2
        target_center_x = target.x + target.width / 2
        target_center_y = target.y + target.height / 2

        # 同一列的相邻节点直接相连，不需要额外途经点。
        if layer_span == 1 and abs(source_center_x - target_center_x) < 0.001:
            waypoints[(edge.source, edge.target)] = []
            continue

        # 相邻层的分支从判断节点侧面离开，再垂直进入目标节点顶部。
        if layer_span == 1:
            direction = -1 if target_center_x < source_center_x else 1
            source_exit_x = source.x if direction < 0 else source.x + source.width
            waypoints[(edge.source, edge.target)] = [
                LayoutPoint(
                    x=source_exit_x + direction * EDGE_VERTICAL_CLEARANCE,
                    y=source_center_y,
                ),
                LayoutPoint(x=target_center_x, y=source_center_y),
                LayoutPoint(
                    x=target_center_x,
                    y=target.y - EDGE_VERTICAL_CLEARANCE,
                ),
            ]
            continue

        # 同一目标的长连线优先左右分流，数量相同时选择源节点所在一侧。
        target_usage = target_lane_usage[edge.target]
        if target_usage[0] != target_usage[1]:
            use_left_lane = target_usage[0] < target_usage[1]
        elif source_center_x != target_center_x:
            use_left_lane = source_center_x < target_center_x
        else:
            use_left_lane = left_lane_count <= right_lane_count

        if use_left_lane:
            lane_x = left_boundary - EDGE_LANE_MARGIN - left_lane_count * EDGE_LANE_SPACING
            left_lane_count += 1
            target_usage[0] += 1
        else:
            lane_x = right_boundary + EDGE_LANE_MARGIN + right_lane_count * EDGE_LANE_SPACING
            right_lane_count += 1
            target_usage[1] += 1

        # 回边从节点侧面进入外侧通道，再向上返回目标节点。
        if layer_span <= 0:
            source_exit_x = (
                source.x - EDGE_VERTICAL_CLEARANCE
                if use_left_lane
                else source.x + source.width + EDGE_VERTICAL_CLEARANCE
            )
            target_entry_x = (
                target.x - EDGE_VERTICAL_CLEARANCE
                if use_left_lane
                else target.x + target.width + EDGE_VERTICAL_CLEARANCE
            )
            waypoints[(edge.source, edge.target)] = [
                LayoutPoint(x=source_exit_x, y=source_center_y),
                LayoutPoint(x=lane_x, y=source_center_y),
                LayoutPoint(x=lane_x, y=target_center_y),
                LayoutPoint(x=target_entry_x, y=target_center_y),
            ]
            continue

        source_exit_y = source.y + source.height + EDGE_VERTICAL_CLEARANCE
        target_entry_y = target.y + target.height / 2
        target_entry_x = (
            target.x - EDGE_VERTICAL_CLEARANCE
            if use_left_lane
            else target.x + target.width + EDGE_VERTICAL_CLEARANCE
        )
        waypoints[(edge.source, edge.target)] = [
            LayoutPoint(x=source_center_x, y=source_exit_y),
            LayoutPoint(x=lane_x, y=source_exit_y),
            LayoutPoint(x=lane_x, y=target_entry_y),
            LayoutPoint(x=target_entry_x, y=target_entry_y),
        ]

    return waypoints


# 将逻辑流程图转换成带坐标的布局流程图。
def layout_flowchart(spec: FlowchartSpec) -> LayoutedFlowchart:
    layers = calculate_node_layers(spec)
    positions = calculate_positions(spec, layers)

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
    edge_waypoints = calculate_edge_waypoints(spec, layout_nodes, layers)
    layout_edges = [
        LayoutEdge(
            source=edge.source,
            target=edge.target,
            label=edge.label,
            points=edge_waypoints[(edge.source, edge.target)],
        )
        for edge in spec.edges
    ]

    return LayoutedFlowchart(
        title=spec.title,
        nodes=layout_nodes,
        edges=layout_edges,
    )
