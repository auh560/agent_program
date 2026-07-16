import base64
import io
import json

from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import ValidationError

from .config import get_settings
from .llm_client import ChatMessage, Role, call_llm
from .models import (
    DetectedFlowchart,
    FlowchartEdge,
    FlowchartNode,
    FlowchartSpec,
    LayoutEdge,
    LayoutNode,
    LayoutedFlowchart,
)
from .parser_agent import extract_json_object


MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_DIMENSION = 2400
SUPPORTED_IMAGE_FORMATS = {"JPEG", "PNG"}

IMAGE_PARSER_SYSTEM_PROMPT = """You are a precise flowchart image reconstruction system.

Analyze the supplied clear flowchart image and return exactly one JSON object.
Do not output Markdown, code fences, explanations, or guessed invisible content.

Structural accuracy is more important than exact colors or fonts.
Preserve every visible node, its text, shape type, relative position, connector direction,
branch label, and visible connector bend. Do not add, remove, merge, or reorder nodes.

Allowed node types: start, end, process, decision.
Use start/end for terminal or rounded terminal shapes, process for rectangles,
and decision for diamonds.

Coordinates use the canvas dimensions specified by the user. x and y are the top-left
corner of a node. Edge points contain visible intermediate bend points only, in order.
Colors are optional #RRGGBB values. Use null when uncertain.

Required JSON schema:
{
  "title": "short title inferred from the image",
  "canvas_width": 1000,
  "canvas_height": 1000,
  "nodes": [
    {
      "id": "unique_lowercase_english_id",
      "type": "start | end | process | decision",
      "text": "exact visible node text",
      "x": 0,
      "y": 0,
      "width": 100,
      "height": 60,
      "fill_color": null,
      "stroke_color": null
    }
  ],
  "edges": [
    {
      "source": "source node id",
      "target": "target node id",
      "label": null,
      "points": [{"x": 0, "y": 0}],
      "stroke_color": null
    }
  ]
}
"""


class InvalidFlowchartImageError(ValueError):
    pass


# 校验并规范化上传图片，修正 EXIF 方向并限制大图尺寸。
def normalize_image(image_bytes: bytes) -> tuple[bytes, int, int]:
    if not image_bytes:
        raise InvalidFlowchartImageError("uploaded image is empty")
    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise InvalidFlowchartImageError("image must not exceed 10 MB")

    try:
        with Image.open(io.BytesIO(image_bytes)) as source_image:
            if source_image.format not in SUPPORTED_IMAGE_FORMATS:
                raise InvalidFlowchartImageError("only PNG and JPEG images are supported")

            image = ImageOps.exif_transpose(source_image)
            image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise InvalidFlowchartImageError("uploaded file is not a valid image") from exc

    if image.width < 200 or image.height < 200:
        raise InvalidFlowchartImageError("image resolution is too small")

    if image.mode == "P" and "transparency" in image.info:
        image = image.convert("RGBA")
    image.thumbnail((MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION), Image.Resampling.LANCZOS)
    if image.mode not in ("RGB", "L"):
        background = Image.new("RGB", image.size, "white")
        if "A" in image.getbands():
            background.paste(image, mask=image.getchannel("A"))
        else:
            background.paste(image.convert("RGB"))
        image = background
    elif image.mode == "L":
        image = image.convert("RGB")

    output = io.BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue(), image.width, image.height


# 按原图宽高比创建不超过 1000 的识别坐标画布。
def calculate_detection_canvas(width: int, height: int) -> tuple[int, int]:
    if width >= height:
        return 1000, max(1, round(1000 * height / width))
    return max(1, round(1000 * width / height)), 1000


# 把规范化后的 PNG 转成 OpenAI-compatible 图片消息。
def build_image_data_url(image_bytes: bytes) -> str:
    encoded_image = base64.b64encode(image_bytes).decode("ascii")
    return f"data:image/png;base64,{encoded_image}"


# 调用视觉模型并返回图片流程图识别结果。
def call_image_parser(
    image_data_url: str,
    canvas_width: int,
    canvas_height: int,
    correction: str | None = None,
) -> DetectedFlowchart:
    correction_text = f"\nPrevious output was invalid. Correct this error:\n{correction}\n" if correction else ""
    user_prompt = f"""Reconstruct this flowchart image.

Use exactly this coordinate canvas:
- canvas_width: {canvas_width}
- canvas_height: {canvas_height}

The returned canvas dimensions must equal those values.{correction_text}
Return the JSON object now.
"""
    result = call_llm(
        [
            ChatMessage(role=Role.SYSTEM, content=IMAGE_PARSER_SYSTEM_PROMPT),
            ChatMessage(
                role=Role.USER,
                content=[
                    {"type": "text", "text": user_prompt},
                    {
                        "type": "image_url",
                        "image_url": {"url": image_data_url, "detail": "high"},
                    },
                ],
            ),
        ],
        temperature=0.1,
        max_tokens=4000,
        model=get_settings().openai_vision_model,
    )
    parsed_json = extract_json_object(result.answer)
    return DetectedFlowchart.model_validate(parsed_json)


# 将图片识别结构转换成现有的逻辑结构和带坐标布局结构。
def convert_detected_flowchart(
    detected: DetectedFlowchart,
) -> tuple[FlowchartSpec, LayoutedFlowchart]:
    spec = FlowchartSpec(
        title=detected.title,
        nodes=[FlowchartNode(id=node.id, type=node.type, text=node.text) for node in detected.nodes],
        edges=[
            FlowchartEdge(source=edge.source, target=edge.target, label=edge.label)
            for edge in detected.edges
        ],
    )
    layouted = LayoutedFlowchart(
        title=detected.title,
        nodes=[
            LayoutNode(
                id=node.id,
                type=node.type,
                text=node.text,
                x=node.x,
                y=node.y,
                width=node.width,
                height=node.height,
                fill_color=node.fill_color,
                stroke_color=node.stroke_color,
            )
            for node in detected.nodes
        ],
        edges=[
            LayoutEdge(
                source=edge.source,
                target=edge.target,
                label=edge.label,
                points=edge.points,
                stroke_color=edge.stroke_color,
            )
            for edge in detected.edges
        ],
    )
    return spec, layouted


# 将清晰流程图图片解析为逻辑结构和原图布局，失败时让模型修复一次。
def parse_flowchart_from_image(image_bytes: bytes) -> tuple[FlowchartSpec, LayoutedFlowchart]:
    normalized_image, width, height = normalize_image(image_bytes)
    canvas_width, canvas_height = calculate_detection_canvas(width, height)
    image_data_url = build_image_data_url(normalized_image)

    try:
        detected = call_image_parser(image_data_url, canvas_width, canvas_height)
    except (json.JSONDecodeError, ValidationError, ValueError) as exc:
        detected = call_image_parser(
            image_data_url,
            canvas_width,
            canvas_height,
            correction=str(exc),
        )

    return convert_detected_flowchart(detected)
