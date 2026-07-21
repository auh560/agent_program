import json

from pydantic import ValidationError

from .flowchart_editor import (
    FlowchartEditApplicationError,
    FlowchartEditPlan,
    apply_edit_plan,
)
from .llm_client import ChatMessage, Role, call_llm
from .models import FlowchartSpec
from .parser_agent import extract_json_object


FLOWCHART_EDIT_SYSTEM_PROMPT = """You are a controlled flowchart editing planner.

Given the current FlowchartSpec and one user modification request, return exactly one
JSON object containing a concise summary and a minimal ordered list of edit operations.
Do not return Markdown, explanations, or a complete replacement FlowchartSpec.
Do not change unrelated nodes or edges.

Allowed operations:
- {"action":"set_title","title":"new title"}
- {"action":"add_node","node":{"id":"id","type":"start|end|process|decision","text":"text"}}
- {"action":"update_node","node_id":"id","type":"optional type","text":"optional text"}
- {"action":"remove_node","node_id":"id"}
- {"action":"add_edge","edge":{"source":"id","target":"id","label":"optional label"}}
- {"action":"update_edge","source":"old id","target":"old id",
   "new_source":"optional id","new_target":"optional id","label":"optional label or null"}
- {"action":"remove_edge","source":"id","target":"id"}

Required response shape:
{
  "summary": "what was changed",
  "operations": [
    {"action": "update_node", "node_id": "example", "text": "new text"}
  ]
}

Rules:
- Use only node ids that exist in the supplied spec, except for add_node.
- New node ids must be unique, short, lowercase, and use letters, numbers, or underscores.
- add_edge and updated edge endpoints must refer to nodes that exist after earlier operations.
- remove_node automatically removes its incident edges; do not remove those edges separately.
- Keep every requested branch direction and label semantically correct.
- Use as few operations as possible.
"""

FLOWCHART_EDIT_REPAIR_SYSTEM_PROMPT = """Repair an invalid flowchart edit plan.

Return exactly one JSON object with summary and operations.
Use only the allowed structured edit operations from the supplied instructions.
Fix the reported validation or application error without changing unrelated content.
Do not return Markdown or explanations.
"""


class FlowchartEditPlanningError(RuntimeError):
    """模型在首次生成和一次修复后仍无法给出可执行计划。"""


def parse_edit_plan_response(text: str) -> FlowchartEditPlan:
    """解析并校验模型返回的结构化修改计划。"""
    return FlowchartEditPlan.model_validate(extract_json_object(text))


def request_edit_plan(
    spec: FlowchartSpec,
    instruction: str,
) -> str:
    """请求模型根据当前结构和用户要求生成最小修改计划。"""
    prompt = f"""Current FlowchartSpec:
{spec.model_dump_json(indent=2)}

User modification request:
{instruction}

Return the edit plan JSON object now.
"""
    result = call_llm(
        [
            ChatMessage(role=Role.SYSTEM, content=FLOWCHART_EDIT_SYSTEM_PROMPT),
            ChatMessage(role=Role.USER, content=prompt),
        ],
        temperature=0.1,
        max_tokens=1800,
    )
    return result.answer


def repair_edit_plan(
    spec: FlowchartSpec,
    instruction: str,
    invalid_response: str,
    error_message: str,
) -> FlowchartEditPlan:
    """让模型根据确定性执行器给出的错误修复一次修改计划。"""
    prompt = f"""Current FlowchartSpec:
{spec.model_dump_json(indent=2)}

User modification request:
{instruction}

Invalid edit plan:
{invalid_response}

Validation or application error:
{error_message}

Return a corrected edit plan JSON object now.
"""
    result = call_llm(
        [
            ChatMessage(
                role=Role.SYSTEM,
                content=FLOWCHART_EDIT_REPAIR_SYSTEM_PROMPT,
            ),
            ChatMessage(role=Role.USER, content=prompt),
        ],
        temperature=0.1,
        max_tokens=1800,
    )
    return parse_edit_plan_response(result.answer)


def edit_flowchart_spec(
    spec: FlowchartSpec,
    instruction: str,
) -> tuple[FlowchartSpec, FlowchartEditPlan]:
    """生成并执行修改计划，首次失败时允许模型修复一次。"""
    raw_response = ""
    try:
        raw_response = request_edit_plan(spec, instruction)
        plan = parse_edit_plan_response(raw_response)
        return apply_edit_plan(spec, plan), plan
    except (
        json.JSONDecodeError,
        ValidationError,
        FlowchartEditApplicationError,
    ) as exc:
        try:
            repaired_plan = repair_edit_plan(
                spec=spec,
                instruction=instruction,
                invalid_response=raw_response,
                error_message=str(exc),
            )
            return apply_edit_plan(spec, repaired_plan), repaired_plan
        except (
            json.JSONDecodeError,
            ValidationError,
            FlowchartEditApplicationError,
        ) as repair_exc:
            raise FlowchartEditPlanningError(
                "model could not produce a valid flowchart edit plan"
            ) from repair_exc
