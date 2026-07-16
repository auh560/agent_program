from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator


class FlowchartNodeType(StrEnum):
    START = "start"
    END = "end"
    PROCESS = "process"
    DECISION = "decision"


class OutputFormat(StrEnum):
    DRAWIO = "drawio"
    PPTX = "pptx"


class FlowchartNode(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    type: FlowchartNodeType
    text: str = Field(min_length=1, max_length=120)

    @field_validator("id", "text")
    @classmethod
    # 去掉节点字段前后空白，并禁止纯空白内容。
    def strip_non_empty_text(cls, value: str) -> str:
        stripped_value = value.strip()
        if not stripped_value:
            raise ValueError("value must not be blank")
        return stripped_value


class FlowchartEdge(BaseModel):
    source: str = Field(min_length=1, max_length=64)
    target: str = Field(min_length=1, max_length=64)
    label: str | None = Field(default=None, max_length=40)

    @field_validator("source", "target")
    @classmethod
    # 去掉连线端点前后空白，并禁止空端点。
    def strip_endpoint(cls, value: str) -> str:
        stripped_value = value.strip()
        if not stripped_value:
            raise ValueError("edge endpoint must not be blank")
        return stripped_value

    @field_validator("label")
    @classmethod
    # 连线标签允许为空；如果去掉空白后为空，就统一转成 None。
    def strip_optional_label(cls, value: str | None) -> str | None:
        if value is None:
            return None

        stripped_value = value.strip()
        return stripped_value or None


class FlowchartSpec(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    nodes: list[FlowchartNode] = Field(min_length=1)
    edges: list[FlowchartEdge] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    # 去掉标题前后空白，并禁止空标题。
    def strip_title(cls, value: str) -> str:
        stripped_value = value.strip()
        if not stripped_value:
            raise ValueError("title must not be blank")
        return stripped_value

    @model_validator(mode="after")
    # 校验整张流程图的节点 id 和连线引用是否有效。
    def validate_graph_references(self) -> "FlowchartSpec":
        node_ids = [node.id for node in self.nodes]
        duplicated_ids = {node_id for node_id in node_ids if node_ids.count(node_id) > 1}
        if duplicated_ids:
            raise ValueError(f"duplicated node ids: {sorted(duplicated_ids)}")

        existing_node_ids = set(node_ids)
        for edge in self.edges:
            if edge.source not in existing_node_ids:
                raise ValueError(f"edge source does not exist: {edge.source}")
            if edge.target not in existing_node_ids:
                raise ValueError(f"edge target does not exist: {edge.target}")
            if edge.source == edge.target:
                raise ValueError(f"self loop is not allowed: {edge.source}")

        return self


class LayoutNode(BaseModel):
    id: str
    type: FlowchartNodeType
    text: str
    x: float
    y: float
    width: float = 160
    height: float = 70
    fill_color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    stroke_color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")


class LayoutPoint(BaseModel):
    x: float
    y: float


class LayoutEdge(BaseModel):
    source: str
    target: str
    label: str | None = None
    points: list[LayoutPoint] = Field(default_factory=list)
    stroke_color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")


class LayoutedFlowchart(BaseModel):
    title: str
    nodes: list[LayoutNode]
    edges: list[LayoutEdge]


class DetectedFlowchartNode(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    type: FlowchartNodeType
    text: str = Field(min_length=1, max_length=120)
    x: float = Field(ge=0, le=2000)
    y: float = Field(ge=0, le=2000)
    width: float = Field(gt=0, le=2000)
    height: float = Field(gt=0, le=2000)
    fill_color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    stroke_color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")


class DetectedFlowchartEdge(BaseModel):
    source: str = Field(min_length=1, max_length=64)
    target: str = Field(min_length=1, max_length=64)
    label: str | None = Field(default=None, max_length=40)
    points: list[LayoutPoint] = Field(default_factory=list)
    stroke_color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")


class DetectedFlowchart(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    canvas_width: float = Field(gt=0, le=2000)
    canvas_height: float = Field(gt=0, le=2000)
    nodes: list[DetectedFlowchartNode] = Field(min_length=1)
    edges: list[DetectedFlowchartEdge] = Field(default_factory=list)

    @model_validator(mode="after")
    # 校验图片识别结果中的节点 id 和连线引用，禁止模型生成悬空连线。
    def validate_graph_references(self) -> "DetectedFlowchart":
        node_ids = [node.id for node in self.nodes]
        if len(node_ids) != len(set(node_ids)):
            raise ValueError("detected flowchart contains duplicated node ids")

        existing_node_ids = set(node_ids)
        for edge in self.edges:
            if edge.source not in existing_node_ids or edge.target not in existing_node_ids:
                raise ValueError("detected edge references a missing node")
            if edge.source == edge.target:
                raise ValueError("detected self loop is not allowed")

        return self


class FlowchartCreateRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    output_format: OutputFormat = OutputFormat.DRAWIO

    @field_validator("text")
    @classmethod
    # API 输入文字必须有实际内容，不能只有空格。
    def strip_text(cls, value: str) -> str:
        stripped_value = value.strip()
        if not stripped_value:
            raise ValueError("text must not be blank")
        return stripped_value


class FlowchartResponse(BaseModel):
    flowchart_id: str
    title: str
    output_format: OutputFormat
    download_url: str
    created_at: str
    nodes_count: int
    edges_count: int


class FlowchartStatus(BaseModel):
    flowchart_id: str
    title: str
    output_format: OutputFormat
    file_path: str
    created_at: str
    nodes_count: int
    edges_count: int


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Any | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail
