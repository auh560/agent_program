from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator, model_validator

from .models import FlowchartSpec, LayoutedFlowchart, OutputFormat


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class MessageInputType(StrEnum):
    TEXT = "text"
    IMAGE = "image"


class RevisionSource(StrEnum):
    TEXT = "text"
    IMAGE = "image"
    EDIT = "edit"
    RESTORE = "restore"


class ConversationMessage(BaseModel):
    message_id: str = Field(pattern=r"^msg_[0-9a-f]{12}$")
    role: MessageRole
    input_type: MessageInputType = MessageInputType.TEXT
    content: str = Field(min_length=1, max_length=4000)
    created_at: datetime
    revision_number: int | None = Field(default=None, ge=1)

    @field_validator("content")
    @classmethod
    def strip_content(cls, value: str) -> str:
        """去掉消息两端空白，并拒绝纯空白消息。"""
        stripped_value = value.strip()
        if not stripped_value:
            raise ValueError("message content must not be blank")
        return stripped_value


class FlowchartRevisionSummary(BaseModel):
    revision_number: int = Field(ge=1)
    parent_revision_number: int | None = Field(default=None, ge=1)
    source: RevisionSource
    source_message_id: str = Field(pattern=r"^msg_[0-9a-f]{12}$")
    created_at: datetime
    nodes_count: int = Field(ge=1)
    edges_count: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_parent_revision(self) -> "FlowchartRevisionSummary":
        """父版本必须早于当前版本，防止产生无效版本链。"""
        if (
            self.parent_revision_number is not None
            and self.parent_revision_number >= self.revision_number
        ):
            raise ValueError("parent revision must be earlier than current revision")
        return self


class FlowchartRevision(FlowchartRevisionSummary):
    spec: FlowchartSpec
    layouted: LayoutedFlowchart


class Conversation(BaseModel):
    conversation_id: str = Field(pattern=r"^conv_[0-9a-f]{12}$")
    title: str = Field(min_length=1, max_length=120)
    created_at: datetime
    updated_at: datetime
    current_revision: int | None = Field(default=None, ge=1)
    messages: list[ConversationMessage] = Field(default_factory=list)
    revisions: list[FlowchartRevisionSummary] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        """规范化会话标题，避免生成空标题目录。"""
        stripped_value = value.strip()
        if not stripped_value:
            raise ValueError("conversation title must not be blank")
        return stripped_value

    @model_validator(mode="after")
    def validate_revision_state(self) -> "Conversation":
        """校验版本号不重复，并确保当前版本真实存在。"""
        revision_numbers = [item.revision_number for item in self.revisions]
        if len(revision_numbers) != len(set(revision_numbers)):
            raise ValueError("conversation contains duplicated revision numbers")

        if self.current_revision is None and revision_numbers:
            raise ValueError("conversation with revisions must have a current revision")
        if self.current_revision is not None and self.current_revision not in revision_numbers:
            raise ValueError("current revision does not exist")
        return self


class ConversationCreateRequest(BaseModel):
    title: str = Field(default="新流程图", min_length=1, max_length=120)

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        """规范化 API 创建会话时传入的标题。"""
        stripped_value = value.strip()
        if not stripped_value:
            raise ValueError("conversation title must not be blank")
        return stripped_value


class FlowchartRevisionResponse(FlowchartRevisionSummary):
    preview_url: str


class ConversationResponse(BaseModel):
    conversation_id: str
    title: str
    created_at: datetime
    updated_at: datetime
    current_revision: int | None
    current_preview_url: str | None
    messages: list[ConversationMessage]
    revisions: list[FlowchartRevisionResponse]


class ConversationSummaryResponse(BaseModel):
    conversation_id: str
    title: str
    created_at: datetime
    updated_at: datetime
    current_revision: int | None


class ConversationExportRequest(BaseModel):
    output_format: OutputFormat
    revision_number: int | None = Field(default=None, ge=1)


class ConversationExportResponse(BaseModel):
    conversation_id: str
    revision_number: int
    output_format: OutputFormat
    download_url: str
