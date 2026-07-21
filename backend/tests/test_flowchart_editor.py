import json
import unittest
from unittest.mock import patch

from backend.app.edit_agent import edit_flowchart_spec
from backend.app.flowchart_editor import (
    FlowchartEditApplicationError,
    FlowchartEditPlan,
    apply_edit_plan,
    has_same_topology,
    preserve_layout_for_content_edit,
)
from backend.app.layout_engine import layout_flowchart
from backend.app.llm_client import LLMResult
from backend.tests.test_conversation_foundation import build_sample_spec


def build_llm_result(answer: dict) -> LLMResult:
    return LLMResult(
        answer=json.dumps(answer, ensure_ascii=False),
        finish_reason="stop",
        usage={},
        elapsed_seconds=0.01,
    )


class FlowchartEditorTests(unittest.TestCase):
    def test_apply_edit_plan_updates_content_and_adds_branch(self) -> None:
        original_spec = build_sample_spec()
        plan = FlowchartEditPlan.model_validate(
            {
                "summary": "修改提交节点并增加驳回分支",
                "operations": [
                    {
                        "action": "update_node",
                        "node_id": "submit",
                        "text": "提交请假申请",
                    },
                    {
                        "action": "add_node",
                        "node": {
                            "id": "reject",
                            "type": "process",
                            "text": "退回修改",
                        },
                    },
                    {
                        "action": "add_edge",
                        "edge": {
                            "source": "review",
                            "target": "reject",
                            "label": "不通过",
                        },
                    },
                ],
            }
        )

        edited_spec = apply_edit_plan(original_spec, plan)

        self.assertEqual(
            next(node for node in edited_spec.nodes if node.id == "submit").text,
            "提交请假申请",
        )
        self.assertIn("reject", {node.id for node in edited_spec.nodes})
        self.assertIn(
            ("review", "reject"),
            {(edge.source, edge.target) for edge in edited_spec.edges},
        )
        self.assertFalse(has_same_topology(original_spec, edited_spec))

    def test_duplicate_edge_is_rejected(self) -> None:
        original_spec = build_sample_spec()
        plan = FlowchartEditPlan.model_validate(
            {
                "summary": "重复添加连线",
                "operations": [
                    {
                        "action": "add_edge",
                        "edge": {
                            "source": "start",
                            "target": "submit",
                        },
                    }
                ],
            }
        )

        with self.assertRaises(FlowchartEditApplicationError):
            apply_edit_plan(original_spec, plan)

    def test_content_only_edit_preserves_layout_coordinates(self) -> None:
        original_spec = build_sample_spec()
        original_layout = layout_flowchart(original_spec)
        plan = FlowchartEditPlan.model_validate(
            {
                "summary": "修改判断节点文字",
                "operations": [
                    {
                        "action": "update_node",
                        "node_id": "review",
                        "text": "主管是否批准",
                    }
                ],
            }
        )
        edited_spec = apply_edit_plan(original_spec, plan)

        self.assertTrue(has_same_topology(original_spec, edited_spec))
        edited_layout = preserve_layout_for_content_edit(
            original_layout,
            edited_spec,
        )

        original_positions = {
            node.id: (node.x, node.y) for node in original_layout.nodes
        }
        edited_positions = {
            node.id: (node.x, node.y) for node in edited_layout.nodes
        }
        self.assertEqual(edited_positions, original_positions)
        self.assertEqual(
            next(node for node in edited_layout.nodes if node.id == "review").text,
            "主管是否批准",
        )

    def test_edit_agent_repairs_an_unusable_plan_once(self) -> None:
        invalid_result = build_llm_result(
            {
                "summary": "修改不存在的节点",
                "operations": [
                    {
                        "action": "update_node",
                        "node_id": "missing",
                        "text": "审批申请",
                    }
                ],
            }
        )
        repaired_result = build_llm_result(
            {
                "summary": "修改提交节点",
                "operations": [
                    {
                        "action": "update_node",
                        "node_id": "submit",
                        "text": "提交请假申请",
                    }
                ],
            }
        )

        with patch(
            "backend.app.edit_agent.call_llm",
            side_effect=[invalid_result, repaired_result],
        ) as call_llm:
            edited_spec, plan = edit_flowchart_spec(
                build_sample_spec(),
                "把提交申请改成提交请假申请",
            )

        self.assertEqual(call_llm.call_count, 2)
        self.assertEqual(plan.summary, "修改提交节点")
        self.assertEqual(
            next(node for node in edited_spec.nodes if node.id == "submit").text,
            "提交请假申请",
        )


if __name__ == "__main__":
    unittest.main()
