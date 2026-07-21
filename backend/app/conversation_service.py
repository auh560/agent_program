from dataclasses import dataclass
from pathlib import Path

from .conversation_models import (
    Conversation,
    MessageInputType,
    MessageRole,
    RevisionSource,
)
from .conversation_storage import (
    ConversationRevisionNotFoundError,
    append_message,
    get_revision_dir,
    load_conversation,
    load_revision,
    save_revision,
)
from .edit_agent import edit_flowchart_spec
from .flowchart_editor import (
    has_same_topology,
    preserve_layout_for_content_edit,
)
from .image_parser_agent import parse_flowchart_from_image
from .layout_engine import layout_flowchart
from .models import OutputFormat
from .parser_agent import parse_flowchart_from_text
from .pipeline import build_output_path, render_flowchart_to_path
from .renderers.svg_renderer import render_svg_to_string


@dataclass(frozen=True)
class ConversationExportResult:
    conversation_id: str
    revision_number: int
    output_format: OutputFormat
    file_path: Path


class ConversationAlreadyInitializedError(RuntimeError):
    """已有流程图的会话不能再次用图片执行首次初始化。"""


class ConversationExportNotFoundError(RuntimeError):
    """请求下载的版本格式尚未生成。"""


def ensure_empty_conversation(conversation_id: str) -> Conversation:
    """首次生成前确认会话尚未创建流程图版本。"""
    conversation = load_conversation(conversation_id)
    if conversation.current_revision is not None:
        raise ConversationAlreadyInitializedError(
            "conversation already has a flowchart; use a text message to edit it"
        )
    return conversation


def initialize_conversation_from_text(
    conversation_id: str,
    text: str,
) -> Conversation:
    """把首条文字消息解析为流程图，并保存版本 1 和 SVG 预览。"""
    ensure_empty_conversation(conversation_id)
    spec = parse_flowchart_from_text(text)
    layouted = layout_flowchart(spec)
    preview_svg = render_svg_to_string(layouted)

    message = append_message(
        conversation_id=conversation_id,
        role=MessageRole.USER,
        content=text,
        input_type=MessageInputType.TEXT,
    )
    revision = save_revision(
        conversation_id=conversation_id,
        source_message_id=message.message_id,
        source=RevisionSource.TEXT,
        spec=spec,
        layouted=layouted,
        preview_svg=preview_svg,
    )
    append_message(
        conversation_id=conversation_id,
        role=MessageRole.ASSISTANT,
        content=f"已生成流程图《{spec.title}》，可以继续提出修改要求。",
        revision_number=revision.revision_number,
    )
    return load_conversation(conversation_id)


def initialize_conversation_from_image(
    conversation_id: str,
    image_bytes: bytes,
    message_content: str,
) -> Conversation:
    """把首张流程图图片解析为流程图，并保留模型识别到的原图布局。"""
    ensure_empty_conversation(conversation_id)
    spec, layouted = parse_flowchart_from_image(image_bytes)
    preview_svg = render_svg_to_string(layouted)

    message = append_message(
        conversation_id=conversation_id,
        role=MessageRole.USER,
        content=message_content,
        input_type=MessageInputType.IMAGE,
    )
    revision = save_revision(
        conversation_id=conversation_id,
        source_message_id=message.message_id,
        source=RevisionSource.IMAGE,
        spec=spec,
        layouted=layouted,
        preview_svg=preview_svg,
    )
    append_message(
        conversation_id=conversation_id,
        role=MessageRole.ASSISTANT,
        content=f"已根据图片生成流程图《{spec.title}》，可以继续提出修改要求。",
        revision_number=revision.revision_number,
    )
    return load_conversation(conversation_id)


def edit_conversation_from_text(
    conversation_id: str,
    instruction: str,
) -> Conversation:
    """根据用户后续文字要求修改当前版本，并保存一个不可变的新版本。"""
    conversation = load_conversation(conversation_id)
    if conversation.current_revision is None:
        return initialize_conversation_from_text(conversation_id, instruction)

    previous_revision = load_revision(
        conversation_id,
        conversation.current_revision,
    )
    edited_spec, edit_plan = edit_flowchart_spec(
        previous_revision.spec,
        instruction,
    )
    if has_same_topology(previous_revision.spec, edited_spec):
        edited_layout = preserve_layout_for_content_edit(
            previous_revision.layouted,
            edited_spec,
        )
    else:
        edited_layout = layout_flowchart(edited_spec)
    preview_svg = render_svg_to_string(edited_layout)

    user_message = append_message(
        conversation_id=conversation_id,
        role=MessageRole.USER,
        content=instruction,
        input_type=MessageInputType.TEXT,
    )
    revision = save_revision(
        conversation_id=conversation_id,
        source_message_id=user_message.message_id,
        source=RevisionSource.EDIT,
        spec=edited_spec,
        layouted=edited_layout,
        preview_svg=preview_svg,
    )
    append_message(
        conversation_id=conversation_id,
        role=MessageRole.ASSISTANT,
        content=f"已完成修改：{edit_plan.summary}",
        revision_number=revision.revision_number,
    )
    return load_conversation(conversation_id)


def process_conversation_text_message(
    conversation_id: str,
    text: str,
) -> Conversation:
    """自动判断文字消息是首次生成，还是对当前版本继续修改。"""
    conversation = load_conversation(conversation_id)
    if conversation.current_revision is None:
        return initialize_conversation_from_text(conversation_id, text)
    return edit_conversation_from_text(conversation_id, text)


def export_conversation_revision(
    conversation_id: str,
    output_format: OutputFormat,
    revision_number: int | None = None,
) -> ConversationExportResult:
    """把当前或指定历史版本渲染为可下载文件，不再次调用模型。"""
    conversation = load_conversation(conversation_id)
    selected_revision = revision_number or conversation.current_revision
    if selected_revision is None:
        raise ConversationRevisionNotFoundError(
            "conversation does not have a flowchart revision"
        )

    revision = load_revision(conversation_id, selected_revision)
    export_dir = get_revision_dir(
        conversation_id,
        selected_revision,
    ) / "exports"
    output_path = build_output_path(export_dir, output_format)
    render_flowchart_to_path(
        revision.layouted,
        output_format,
        output_path,
    )
    return ConversationExportResult(
        conversation_id=conversation_id,
        revision_number=selected_revision,
        output_format=output_format,
        file_path=output_path,
    )


def get_conversation_export(
    conversation_id: str,
    revision_number: int,
    output_format: OutputFormat,
) -> ConversationExportResult:
    """查找已经生成的会话导出文件。"""
    load_revision(conversation_id, revision_number)
    export_dir = get_revision_dir(conversation_id, revision_number) / "exports"
    output_path = build_output_path(export_dir, output_format)
    if not output_path.is_file():
        raise ConversationExportNotFoundError(
            f"export not found: {conversation_id}/{revision_number}/{output_format}"
        )

    return ConversationExportResult(
        conversation_id=conversation_id,
        revision_number=revision_number,
        output_format=output_format,
        file_path=output_path,
    )
