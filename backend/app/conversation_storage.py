import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4

from pydantic import ValidationError

from .config import OUTPUTS_DIR
from .conversation_models import (
    Conversation,
    ConversationMessage,
    FlowchartRevision,
    FlowchartRevisionSummary,
    MessageInputType,
    MessageRole,
    RevisionSource,
)
from .models import FlowchartSpec, LayoutedFlowchart


CONVERSATIONS_DIR = OUTPUTS_DIR / "conversations"
CONVERSATION_ID_PATTERN = re.compile(r"^conv_[0-9a-f]{12}$")
STORAGE_LOCK = RLock()
logger = logging.getLogger(__name__)


class ConversationStorageError(RuntimeError):
    """会话文件缺失、损坏或无法写入时抛出的存储异常。"""


class ConversationNotFoundError(ConversationStorageError):
    """请求的会话不存在。"""


class ConversationRevisionNotFoundError(ConversationStorageError):
    """请求的流程图版本不存在。"""


def utc_now() -> datetime:
    """统一生成带 UTC 时区的时间，避免本地时区混入持久化数据。"""
    return datetime.now(timezone.utc)


def generate_conversation_id() -> str:
    """生成不会暴露用户信息的短会话 id。"""
    return f"conv_{uuid4().hex[:12]}"


def generate_message_id() -> str:
    """生成会话内消息 id。"""
    return f"msg_{uuid4().hex[:12]}"


def validate_conversation_id(conversation_id: str) -> None:
    """限制目录参数格式，避免路径穿越。"""
    if not CONVERSATION_ID_PATTERN.fullmatch(conversation_id):
        raise ConversationNotFoundError(f"invalid conversation id: {conversation_id}")


def get_conversation_dir(conversation_id: str) -> Path:
    """返回会话目录路径。"""
    validate_conversation_id(conversation_id)
    return CONVERSATIONS_DIR / conversation_id


def get_revision_dir(conversation_id: str, revision_number: int) -> Path:
    """返回指定版本目录路径。"""
    if revision_number < 1:
        raise ConversationRevisionNotFoundError(
            f"invalid revision number: {revision_number}"
        )
    return get_conversation_dir(conversation_id) / "revisions" / str(revision_number)


def write_json_file(path: Path, data: object) -> None:
    """通过同目录临时文件原子写入 JSON。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(f"{path.suffix}.tmp")
    temporary_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary_path.replace(path)


def write_text_file(path: Path, content: str) -> None:
    """通过同目录临时文件原子写入文本。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(f"{path.suffix}.tmp")
    temporary_path.write_text(content, encoding="utf-8")
    temporary_path.replace(path)


def save_conversation(conversation: Conversation) -> None:
    """保存会话清单，消息和版本摘要都以它为索引。"""
    conversation_path = get_conversation_dir(conversation.conversation_id) / "conversation.json"
    write_json_file(conversation_path, conversation.model_dump(mode="json"))


def create_conversation(title: str) -> Conversation:
    """创建一个尚未生成流程图版本的新会话。"""
    now = utc_now()
    conversation = Conversation(
        conversation_id=generate_conversation_id(),
        title=title,
        created_at=now,
        updated_at=now,
    )

    with STORAGE_LOCK:
        save_conversation(conversation)
    return conversation


def load_conversation(conversation_id: str) -> Conversation:
    """读取并校验会话清单。"""
    conversation_path = get_conversation_dir(conversation_id) / "conversation.json"
    if not conversation_path.is_file():
        raise ConversationNotFoundError(f"conversation not found: {conversation_id}")

    try:
        raw_data = json.loads(conversation_path.read_text(encoding="utf-8"))
        return Conversation.model_validate(raw_data)
    except (OSError, UnicodeError, json.JSONDecodeError, ValidationError) as exc:
        raise ConversationStorageError(
            f"failed to load conversation: {conversation_id}"
        ) from exc


def list_conversations() -> list[Conversation]:
    """读取有效会话并按最近更新时间倒序排列。"""
    conversations: list[Conversation] = []
    if not CONVERSATIONS_DIR.is_dir():
        return conversations

    for conversation_path in CONVERSATIONS_DIR.glob("*/conversation.json"):
        try:
            raw_data = json.loads(conversation_path.read_text(encoding="utf-8"))
            conversations.append(Conversation.model_validate(raw_data))
        except (OSError, UnicodeError, json.JSONDecodeError, ValidationError) as exc:
            logger.warning(
                "Skipped invalid conversation file %s: %s",
                conversation_path,
                exc,
            )

    conversations.sort(key=lambda item: item.updated_at, reverse=True)
    return conversations


def append_message(
    conversation_id: str,
    role: MessageRole,
    content: str,
    input_type: MessageInputType = MessageInputType.TEXT,
    revision_number: int | None = None,
) -> ConversationMessage:
    """追加一条消息，并同步更新会话修改时间。"""
    message = ConversationMessage(
        message_id=generate_message_id(),
        role=role,
        input_type=input_type,
        content=content,
        created_at=utc_now(),
        revision_number=revision_number,
    )

    with STORAGE_LOCK:
        conversation = load_conversation(conversation_id)
        conversation.messages.append(message)
        conversation.updated_at = message.created_at
        save_conversation(conversation)
    return message


def save_revision(
    conversation_id: str,
    source_message_id: str,
    source: RevisionSource,
    spec: FlowchartSpec,
    layouted: LayoutedFlowchart,
    preview_svg: str,
) -> FlowchartRevision:
    """保存不可变流程图版本，并把会话当前版本指向它。"""
    with STORAGE_LOCK:
        conversation = load_conversation(conversation_id)
        if not any(
            message.message_id == source_message_id
            for message in conversation.messages
        ):
            raise ConversationStorageError(
                f"source message does not exist: {source_message_id}"
            )

        revision_number = (
            max(
                (item.revision_number for item in conversation.revisions),
                default=0,
            )
            + 1
        )
        created_at = utc_now()
        summary = FlowchartRevisionSummary(
            revision_number=revision_number,
            parent_revision_number=conversation.current_revision,
            source=source,
            source_message_id=source_message_id,
            created_at=created_at,
            nodes_count=len(spec.nodes),
            edges_count=len(spec.edges),
        )
        revision = FlowchartRevision(
            **summary.model_dump(),
            spec=spec,
            layouted=layouted,
        )

        revision_dir = get_revision_dir(conversation_id, revision_number)
        write_json_file(revision_dir / "spec.json", spec.model_dump(mode="json"))
        write_json_file(revision_dir / "layout.json", layouted.model_dump(mode="json"))
        write_text_file(revision_dir / "preview.svg", preview_svg)

        conversation.revisions.append(summary)
        conversation.current_revision = revision_number
        conversation.updated_at = created_at
        save_conversation(conversation)
        return revision


def load_revision(
    conversation_id: str,
    revision_number: int,
) -> FlowchartRevision:
    """读取指定版本的逻辑结构和布局结构。"""
    conversation = load_conversation(conversation_id)
    summary = next(
        (
            item
            for item in conversation.revisions
            if item.revision_number == revision_number
        ),
        None,
    )
    if summary is None:
        raise ConversationRevisionNotFoundError(
            f"revision not found: {conversation_id}/{revision_number}"
        )

    revision_dir = get_revision_dir(conversation_id, revision_number)
    try:
        spec = FlowchartSpec.model_validate_json(
            (revision_dir / "spec.json").read_text(encoding="utf-8")
        )
        layouted = LayoutedFlowchart.model_validate_json(
            (revision_dir / "layout.json").read_text(encoding="utf-8")
        )
    except (OSError, UnicodeError, ValidationError) as exc:
        raise ConversationStorageError(
            f"failed to load revision: {conversation_id}/{revision_number}"
        ) from exc

    return FlowchartRevision(
        **summary.model_dump(),
        spec=spec,
        layouted=layouted,
    )


def get_preview_path(conversation_id: str, revision_number: int) -> Path:
    """返回已存在的 SVG 预览路径。"""
    preview_path = get_revision_dir(conversation_id, revision_number) / "preview.svg"
    if not preview_path.is_file():
        raise ConversationRevisionNotFoundError(
            f"preview not found: {conversation_id}/{revision_number}"
        )
    return preview_path
