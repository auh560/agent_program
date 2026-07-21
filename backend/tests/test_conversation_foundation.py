import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

from backend.app.conversation_models import (
    MessageInputType,
    MessageRole,
    RevisionSource,
)
from backend.app.conversation_storage import (
    append_message,
    create_conversation,
    get_preview_path,
    list_conversations,
    load_conversation,
    load_revision,
    save_revision,
)
from backend.app.layout_engine import layout_flowchart
from backend.app.models import (
    FlowchartEdge,
    FlowchartNode,
    FlowchartNodeType,
    FlowchartSpec,
)
from backend.app.renderers.svg_renderer import render_svg_to_string


def build_sample_spec() -> FlowchartSpec:
    return FlowchartSpec(
        title="请假审批",
        nodes=[
            FlowchartNode(id="start", type=FlowchartNodeType.START, text="开始"),
            FlowchartNode(id="submit", type=FlowchartNodeType.PROCESS, text="提交申请"),
            FlowchartNode(id="review", type=FlowchartNodeType.DECISION, text="是否通过"),
            FlowchartNode(id="end", type=FlowchartNodeType.END, text="结束"),
        ],
        edges=[
            FlowchartEdge(source="start", target="submit"),
            FlowchartEdge(source="submit", target="review"),
            FlowchartEdge(source="review", target="end", label="通过"),
        ],
    )


class ConversationFoundationTests(unittest.TestCase):
    def test_svg_renderer_outputs_nodes_edges_and_arrow_marker(self) -> None:
        layouted = layout_flowchart(build_sample_spec())

        svg = render_svg_to_string(layouted)
        root = ET.fromstring(svg)

        namespace = {"svg": "http://www.w3.org/2000/svg"}
        self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
        self.assertEqual(len(root.findall(".//svg:polyline", namespace)), 3)
        self.assertEqual(len(root.findall(".//svg:marker", namespace)), 1)
        self.assertIn("请假审批", svg)
        self.assertIn("marker-end=\"url(#arrowhead)\"", svg)

    def test_conversation_storage_persists_message_revision_and_preview(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            storage_root = Path(temporary_dir) / "conversations"
            with patch(
                "backend.app.conversation_storage.CONVERSATIONS_DIR",
                storage_root,
            ):
                conversation = create_conversation("请假审批流程")
                message = append_message(
                    conversation.conversation_id,
                    role=MessageRole.USER,
                    content="生成一个请假审批流程",
                    input_type=MessageInputType.TEXT,
                )

                spec = build_sample_spec()
                layouted = layout_flowchart(spec)
                preview_svg = render_svg_to_string(layouted)
                saved_revision = save_revision(
                    conversation_id=conversation.conversation_id,
                    source_message_id=message.message_id,
                    source=RevisionSource.TEXT,
                    spec=spec,
                    layouted=layouted,
                    preview_svg=preview_svg,
                )

                loaded_conversation = load_conversation(conversation.conversation_id)
                conversation_list = list_conversations()
                loaded_revision = load_revision(conversation.conversation_id, 1)
                preview_path = get_preview_path(conversation.conversation_id, 1)

                self.assertEqual(saved_revision.revision_number, 1)
                self.assertEqual(loaded_conversation.current_revision, 1)
                self.assertEqual(len(loaded_conversation.messages), 1)
                self.assertEqual(len(loaded_conversation.revisions), 1)
                self.assertEqual(
                    [item.conversation_id for item in conversation_list],
                    [conversation.conversation_id],
                )
                self.assertEqual(loaded_revision.spec, spec)
                self.assertTrue(preview_path.is_file())
                self.assertIn("<svg", preview_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
