import asyncio
import tempfile
import unittest
import zipfile
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

from starlette.datastructures import Headers, UploadFile

from backend.app.conversation_models import (
    ConversationCreateRequest,
    ConversationExportRequest,
)
from backend.app.errors import APIError
from backend.app.flowchart_editor import FlowchartEditPlan
from backend.app.layout_engine import layout_flowchart
from backend.app.main import (
    app,
    create_conversation_export,
    create_conversation_endpoint,
    create_conversation_message,
    download_conversation_export,
    get_conversation_endpoint,
    preview_current_conversation_revision,
)
from backend.app.models import OutputFormat
from backend.tests.test_conversation_foundation import build_sample_spec


class ConversationAPITests(unittest.TestCase):
    def test_text_message_creates_first_revision_and_svg_preview(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            storage_root = Path(temporary_dir) / "conversations"
            edited_spec = build_sample_spec().model_copy(deep=True)
            edited_spec.nodes[1].text = "提交请假申请"
            edit_plan = FlowchartEditPlan.model_validate(
                {
                    "summary": "将提交节点改为提交请假申请",
                    "operations": [
                        {
                            "action": "update_node",
                            "node_id": "submit",
                            "text": "提交请假申请",
                        }
                    ],
                }
            )
            with (
                patch(
                    "backend.app.conversation_storage.CONVERSATIONS_DIR",
                    storage_root,
                ),
                patch(
                    "backend.app.conversation_service.parse_flowchart_from_text",
                    return_value=build_sample_spec(),
                ),
                patch(
                    "backend.app.conversation_service.edit_flowchart_spec",
                    return_value=(edited_spec, edit_plan),
                ),
            ):
                create_response = create_conversation_endpoint(
                    ConversationCreateRequest(title="请假审批")
                )
                conversation_id = create_response.conversation_id

                message_response = asyncio.run(
                    create_conversation_message(
                        conversation_id=conversation_id,
                        text="生成一个请假审批流程",
                        image=None,
                    )
                )
                self.assertEqual(message_response.current_revision, 1)
                self.assertEqual(len(message_response.messages), 2)
                self.assertEqual(len(message_response.revisions), 1)
                self.assertEqual(
                    message_response.current_preview_url,
                    f"/conversations/{conversation_id}/preview",
                )

                preview_response = preview_current_conversation_revision(
                    conversation_id
                )
                self.assertEqual(preview_response.media_type, "image/svg+xml")
                self.assertIn(
                    "<svg",
                    Path(preview_response.path).read_text(encoding="utf-8"),
                )

                edited_response = asyncio.run(
                    create_conversation_message(
                        conversation_id=conversation_id,
                        text="把提交申请改成提交请假申请",
                        image=None,
                    )
                )
                self.assertEqual(edited_response.current_revision, 2)
                self.assertEqual(len(edited_response.messages), 4)
                self.assertEqual(len(edited_response.revisions), 2)
                self.assertEqual(
                    edited_response.revisions[1].parent_revision_number,
                    1,
                )
                self.assertEqual(edited_response.revisions[1].source, "edit")
                self.assertIn(
                    "提交请假申请",
                    Path(
                        preview_current_conversation_revision(
                            conversation_id
                        ).path
                    ).read_text(encoding="utf-8"),
                )

                drawio_export = asyncio.run(
                    create_conversation_export(
                        conversation_id=conversation_id,
                        request=ConversationExportRequest(
                            output_format=OutputFormat.DRAWIO,
                            revision_number=1,
                        ),
                    )
                )
                self.assertEqual(drawio_export.revision_number, 1)
                drawio_download = download_conversation_export(
                    conversation_id=conversation_id,
                    revision_number=1,
                    output_format=OutputFormat.DRAWIO,
                )
                drawio_path = Path(drawio_download.path)
                self.assertTrue(drawio_path.is_file())
                ET.parse(drawio_path)
                self.assertIn(
                    "提交申请",
                    drawio_path.read_text(encoding="utf-8"),
                )

                pptx_export = asyncio.run(
                    create_conversation_export(
                        conversation_id=conversation_id,
                        request=ConversationExportRequest(
                            output_format=OutputFormat.PPTX,
                        ),
                    )
                )
                self.assertEqual(pptx_export.revision_number, 2)
                pptx_download = download_conversation_export(
                    conversation_id=conversation_id,
                    revision_number=2,
                    output_format=OutputFormat.PPTX,
                )
                pptx_path = Path(pptx_download.path)
                self.assertTrue(pptx_path.is_file())
                with zipfile.ZipFile(pptx_path) as presentation:
                    self.assertIn("ppt/presentation.xml", presentation.namelist())

    def test_image_message_uses_image_parser_and_records_image_input(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            storage_root = Path(temporary_dir) / "conversations"
            spec = build_sample_spec()
            with (
                patch(
                    "backend.app.conversation_storage.CONVERSATIONS_DIR",
                    storage_root,
                ),
                patch(
                    "backend.app.conversation_service.parse_flowchart_from_image",
                    return_value=(spec, layout_flowchart(spec)),
                ) as image_parser,
            ):
                conversation = create_conversation_endpoint(
                    ConversationCreateRequest(title="图片复刻")
                )
                upload = UploadFile(
                    file=BytesIO(b"fake image bytes"),
                    filename="source.png",
                    headers=Headers({"content-type": "image/png"}),
                )

                response = asyncio.run(
                    create_conversation_message(
                        conversation_id=conversation.conversation_id,
                        text="复刻这张流程图",
                        image=upload,
                    )
                )

                image_parser.assert_called_once_with(b"fake image bytes")
                self.assertEqual(response.current_revision, 1)
                self.assertEqual(response.messages[0].input_type, "image")
                self.assertEqual(response.messages[0].content, "复刻这张流程图")
                self.assertEqual(response.revisions[0].source, "image")

    def test_missing_conversation_returns_business_error(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            storage_root = Path(temporary_dir) / "conversations"
            with patch(
                "backend.app.conversation_storage.CONVERSATIONS_DIR",
                storage_root,
            ):
                with self.assertRaises(APIError) as raised_error:
                    get_conversation_endpoint("conv_000000000000")

        self.assertEqual(raised_error.exception.status_code, 404)
        self.assertEqual(raised_error.exception.code, "CONVERSATION_NOT_FOUND")

    def test_conversation_routes_are_registered(self) -> None:
        route_paths = {route.path for route in app.routes}

        self.assertIn("/conversations", route_paths)
        self.assertIn("/conversations/{conversation_id}", route_paths)
        self.assertIn("/conversations/{conversation_id}/messages", route_paths)
        self.assertIn("/conversations/{conversation_id}/preview", route_paths)
        self.assertIn(
            "/conversations/{conversation_id}/revisions/{revision_number}/preview",
            route_paths,
        )
        self.assertIn(
            "/conversations/{conversation_id}/exports",
            route_paths,
        )
        self.assertIn(
            "/conversations/{conversation_id}/revisions/{revision_number}"
            "/exports/{output_format}/download",
            route_paths,
        )


if __name__ == "__main__":
    unittest.main()
