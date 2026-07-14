import json
import re

from pydantic import ValidationError

from .llm_client import ChatMessage, Role, call_llm
from .models import FlowchartSpec


FLOWCHART_PARSER_SYSTEM_PROMPT = """You are a flowchart structure parser.

Convert the user's process description into one valid JSON object.
Do not output Markdown.
Do not output code fences.
Do not output explanations.

The JSON object must match this schema:
{
  "title": "short flowchart title",
  "nodes": [
    {
      "id": "stable_unique_english_id",
      "type": "start" | "end" | "process" | "decision",
      "text": "node text"
    }
  ],
  "edges": [
    {
      "source": "source node id",
      "target": "target node id",
      "label": "optional edge label"
    }
  ]
}

Rules:
- Use source and target for edges. Do not use from or to.
- Node ids must be unique, short, lowercase, and use only letters, numbers, and underscores.
- Include one start node when the process has a clear beginning.
- Include one end node when the process has a clear ending.
- Use decision nodes for yes/no or conditional branches.
- For decision branches, use concise labels such as "是", "否", "成功", "失败".
- Every edge source and target must refer to an existing node id.
- Keep node text concise and human-readable.
"""


FLOWCHART_REPAIR_SYSTEM_PROMPT = """You repair invalid flowchart JSON.

Return exactly one valid JSON object matching the required FlowchartSpec schema.
Do not output Markdown, code fences, or explanations.
Use only these node types: start, end, process, decision.
Use source and target in edges.
"""


# 从模型返回文本中提取 JSON 对象。
def extract_json_object(text: str) -> dict:
    cleaned_text = text.strip()

    if cleaned_text.startswith("```"):
        cleaned_text = re.sub(r"^```(?:json)?\s*", "", cleaned_text)
        cleaned_text = re.sub(r"\s*```$", "", cleaned_text)

    try:
        return json.loads(cleaned_text)
    except json.JSONDecodeError:
        # 有些模型会在 JSON 前后添加解释文字，这里兜底提取最外层对象。
        match = re.search(r"\{.*\}", cleaned_text, flags=re.DOTALL)
        if match is None:
            raise
        return json.loads(match.group(0))


# 把模型返回文本解析并校验成 FlowchartSpec。
def parse_flowchart_response(text: str) -> FlowchartSpec:
    parsed_json = extract_json_object(text)
    return FlowchartSpec.model_validate(parsed_json)


# 当模型第一次输出不合法时，再让模型根据错误信息修复一次。
def repair_flowchart_response(
    user_text: str,
    invalid_response: str,
    error_message: str,
) -> FlowchartSpec:
    repair_prompt = f"""Original user process description:
{user_text}

Invalid model response:
{invalid_response}

Validation or parsing error:
{error_message}

Please return a corrected FlowchartSpec JSON object.
"""

    result = call_llm(
        [
            ChatMessage(role=Role.SYSTEM, content=FLOWCHART_REPAIR_SYSTEM_PROMPT),
            ChatMessage(role=Role.USER, content=repair_prompt),
        ],
        temperature=0.1,
        max_tokens=1200,
    )
    return parse_flowchart_response(result.answer)


# 将用户的自然语言流程描述转换成结构化流程图。
def parse_flowchart_from_text(text: str) -> FlowchartSpec:
    user_prompt = f"""Process description:
{text}

Return the FlowchartSpec JSON object now.
"""

    result = call_llm(
        [
            ChatMessage(role=Role.SYSTEM, content=FLOWCHART_PARSER_SYSTEM_PROMPT),
            ChatMessage(role=Role.USER, content=user_prompt),
        ],
        temperature=0.1,
        max_tokens=1200,
    )

    try:
        return parse_flowchart_response(result.answer)
    except (json.JSONDecodeError, ValidationError, ValueError) as exc:
        return repair_flowchart_response(
            user_text=text,
            invalid_response=result.answer,
            error_message=str(exc),
        )
