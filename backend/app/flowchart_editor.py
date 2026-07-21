from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

from .models import (
    FlowchartEdge,
    FlowchartNode,
    FlowchartNodeType,
    FlowchartSpec,
    LayoutEdge,
    LayoutNode,
    LayoutedFlowchart,
)


class SetTitleOperation(BaseModel):
    action: Literal["set_title"]
    title: str = Field(min_length=1, max_length=120)


class AddNodeOperation(BaseModel):
    action: Literal["add_node"]
    node: FlowchartNode


class UpdateNodeOperation(BaseModel):
    action: Literal["update_node"]
    node_id: str = Field(min_length=1, max_length=64)
    type: FlowchartNodeType | None = None
    text: str | None = Field(default=None, min_length=1, max_length=120)

    @model_validator(mode="after")
    def require_update_field(self) -> "UpdateNodeOperation":
        """节点更新至少要包含类型或文字中的一项。"""
        if self.type is None and self.text is None:
            raise ValueError("update_node requires type or text")
        return self


class RemoveNodeOperation(BaseModel):
    action: Literal["remove_node"]
    node_id: str = Field(min_length=1, max_length=64)


class AddEdgeOperation(BaseModel):
    action: Literal["add_edge"]
    edge: FlowchartEdge


class UpdateEdgeOperation(BaseModel):
    action: Literal["update_edge"]
    source: str = Field(min_length=1, max_length=64)
    target: str = Field(min_length=1, max_length=64)
    new_source: str | None = Field(default=None, min_length=1, max_length=64)
    new_target: str | None = Field(default=None, min_length=1, max_length=64)
    label: str | None = Field(default=None, max_length=40)

    @model_validator(mode="after")
    def require_update_field(self) -> "UpdateEdgeOperation":
        """连线更新必须显式包含新端点或 label，label=null 表示清空标签。"""
        editable_fields = {"new_source", "new_target", "label"}
        if not editable_fields.intersection(self.model_fields_set):
            raise ValueError(
                "update_edge requires new_source, new_target, or label"
            )
        return self


class RemoveEdgeOperation(BaseModel):
    action: Literal["remove_edge"]
    source: str = Field(min_length=1, max_length=64)
    target: str = Field(min_length=1, max_length=64)


FlowchartEditOperation = Annotated[
    SetTitleOperation
    | AddNodeOperation
    | UpdateNodeOperation
    | RemoveNodeOperation
    | AddEdgeOperation
    | UpdateEdgeOperation
    | RemoveEdgeOperation,
    Field(discriminator="action"),
]


class FlowchartEditPlan(BaseModel):
    summary: str = Field(min_length=1, max_length=240)
    operations: list[FlowchartEditOperation] = Field(min_length=1, max_length=20)


class FlowchartEditApplicationError(ValueError):
    """修改操作无法安全应用到当前流程图。"""


def find_node_index(nodes: list[FlowchartNode], node_id: str) -> int:
    """查找节点位置，不存在时返回 -1。"""
    return next(
        (index for index, node in enumerate(nodes) if node.id == node_id),
        -1,
    )


def find_edge_indices(
    edges: list[FlowchartEdge],
    source: str,
    target: str,
) -> list[int]:
    """按端点查找连线，返回全部匹配位置以便检查歧义。"""
    return [
        index
        for index, edge in enumerate(edges)
        if edge.source == source and edge.target == target
    ]


def ensure_unique_edges(edges: list[FlowchartEdge]) -> None:
    """禁止两个节点之间出现重复有向连线。"""
    edge_keys = [(edge.source, edge.target) for edge in edges]
    duplicated_keys = {
        edge_key for edge_key in edge_keys if edge_keys.count(edge_key) > 1
    }
    if duplicated_keys:
        raise FlowchartEditApplicationError(
            f"duplicated edges are not allowed: {sorted(duplicated_keys)}"
        )


def update_node(
    nodes: list[FlowchartNode],
    operation: UpdateNodeOperation,
) -> None:
    """更新现有节点的类型或文字。"""
    node_index = find_node_index(nodes, operation.node_id)
    if node_index < 0:
        raise FlowchartEditApplicationError(
            f"node does not exist: {operation.node_id}"
        )

    node_data = nodes[node_index].model_dump()
    if operation.type is not None:
        node_data["type"] = operation.type
    if operation.text is not None:
        node_data["text"] = operation.text
    nodes[node_index] = FlowchartNode.model_validate(node_data)


def update_edge(
    edges: list[FlowchartEdge],
    operation: UpdateEdgeOperation,
) -> None:
    """更新一条由原 source 和 target 唯一确定的连线。"""
    edge_indices = find_edge_indices(edges, operation.source, operation.target)
    if not edge_indices:
        raise FlowchartEditApplicationError(
            f"edge does not exist: {operation.source} -> {operation.target}"
        )
    if len(edge_indices) > 1:
        raise FlowchartEditApplicationError(
            f"edge selector is ambiguous: {operation.source} -> {operation.target}"
        )

    edge_data = edges[edge_indices[0]].model_dump()
    if operation.new_source is not None:
        edge_data["source"] = operation.new_source
    if operation.new_target is not None:
        edge_data["target"] = operation.new_target
    if "label" in operation.model_fields_set:
        edge_data["label"] = operation.label
    edges[edge_indices[0]] = FlowchartEdge.model_validate(edge_data)


def apply_edit_plan(
    spec: FlowchartSpec,
    plan: FlowchartEditPlan,
) -> FlowchartSpec:
    """按顺序执行结构化操作，并返回重新校验后的新流程图。"""
    title = spec.title
    nodes = [node.model_copy(deep=True) for node in spec.nodes]
    edges = [edge.model_copy(deep=True) for edge in spec.edges]

    for operation in plan.operations:
        if isinstance(operation, SetTitleOperation):
            title = operation.title
        elif isinstance(operation, AddNodeOperation):
            if find_node_index(nodes, operation.node.id) >= 0:
                raise FlowchartEditApplicationError(
                    f"node already exists: {operation.node.id}"
                )
            nodes.append(operation.node)
        elif isinstance(operation, UpdateNodeOperation):
            update_node(nodes, operation)
        elif isinstance(operation, RemoveNodeOperation):
            node_index = find_node_index(nodes, operation.node_id)
            if node_index < 0:
                raise FlowchartEditApplicationError(
                    f"node does not exist: {operation.node_id}"
                )
            nodes.pop(node_index)
            edges = [
                edge
                for edge in edges
                if edge.source != operation.node_id
                and edge.target != operation.node_id
            ]
        elif isinstance(operation, AddEdgeOperation):
            edges.append(operation.edge)
        elif isinstance(operation, UpdateEdgeOperation):
            update_edge(edges, operation)
        elif isinstance(operation, RemoveEdgeOperation):
            edge_indices = find_edge_indices(
                edges,
                operation.source,
                operation.target,
            )
            if len(edge_indices) != 1:
                raise FlowchartEditApplicationError(
                    f"edge must exist exactly once: "
                    f"{operation.source} -> {operation.target}"
                )
            edges.pop(edge_indices[0])

    ensure_unique_edges(edges)
    edited_spec = FlowchartSpec(title=title, nodes=nodes, edges=edges)
    if edited_spec == spec:
        raise FlowchartEditApplicationError("edit plan did not change the flowchart")
    return edited_spec


def has_same_topology(
    previous_spec: FlowchartSpec,
    edited_spec: FlowchartSpec,
) -> bool:
    """判断修改是否只涉及标题、节点文字/类型或连线标签。"""
    previous_node_ids = {node.id for node in previous_spec.nodes}
    edited_node_ids = {node.id for node in edited_spec.nodes}
    previous_edge_keys = {
        (edge.source, edge.target) for edge in previous_spec.edges
    }
    edited_edge_keys = {
        (edge.source, edge.target) for edge in edited_spec.edges
    }
    return (
        previous_node_ids == edited_node_ids
        and previous_edge_keys == edited_edge_keys
    )


def preserve_layout_for_content_edit(
    previous_layout: LayoutedFlowchart,
    edited_spec: FlowchartSpec,
) -> LayoutedFlowchart:
    """拓扑不变时保留坐标、尺寸和颜色，只同步逻辑内容。"""
    previous_nodes = {node.id: node for node in previous_layout.nodes}
    previous_edges = {
        (edge.source, edge.target): edge for edge in previous_layout.edges
    }

    nodes = [
        LayoutNode(
            **previous_nodes[node.id].model_dump(
                exclude={"type", "text"}
            ),
            type=node.type,
            text=node.text,
        )
        for node in edited_spec.nodes
    ]
    edges = [
        LayoutEdge(
            **previous_edges[(edge.source, edge.target)].model_dump(
                exclude={"label"}
            ),
            label=edge.label,
        )
        for edge in edited_spec.edges
    ]
    return LayoutedFlowchart(
        title=edited_spec.title,
        nodes=nodes,
        edges=edges,
    )
