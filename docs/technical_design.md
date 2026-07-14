# Flowchart Agent Technical Design

## 1. 总体架构

项目采用前后端分离。

```text
React Web Frontend
        |
        v
FastAPI Backend
        |
        v
Flowchart Agent Pipeline
        |
        +--> LLM Parser
        +--> Schema Validator
        +--> Layout Engine
        +--> draw.io Renderer
        +--> PPTX Renderer
        +--> File Store
```

第一版 Agent 采用受控流水线，不采用完全自由的多步 Agent。

原因：

```text
1. 文件生成要求稳定
2. 流程图结构需要可校验
3. 自动布局和渲染更适合由程序控制
4. LLM 只负责自然语言理解和结构化输出
```

## 2. 技术栈

后端：

```text
Python
FastAPI
Pydantic
现有 OpenAI-compatible LLM API
```

前端：

```text
React
Vite
TypeScript 可后续考虑，第一版可以先用 JavaScript
```

文件生成：

```text
draw.io：生成 XML / .drawio 文件
PPTX：python-pptx
```

存储：

```text
第一版：本地文件 + jsonl / JSON metadata
后续：SQLite
```

## 3. 核心数据结构

项目核心数据结构是 FlowchartSpec。

```json
{
  "title": "用户登录流程",
  "nodes": [
    {"id": "start", "type": "start", "text": "开始"},
    {"id": "input", "type": "process", "text": "输入账号密码"},
    {"id": "check", "type": "decision", "text": "校验是否成功"},
    {"id": "success", "type": "process", "text": "进入首页"},
    {"id": "fail", "type": "process", "text": "提示错误"}
  ],
  "edges": [
    {"from": "start", "to": "input"},
    {"from": "input", "to": "check"},
    {"from": "check", "to": "success", "label": "是"},
    {"from": "check", "to": "fail", "label": "否"}
  ]
}
```

对应 Pydantic 模型建议：

```python
class FlowchartNode(BaseModel):
    id: str
    type: Literal["start", "end", "process", "decision"]
    text: str


class FlowchartEdge(BaseModel):
    source: str
    target: str
    label: str | None = None


class FlowchartSpec(BaseModel):
    title: str
    nodes: list[FlowchartNode]
    edges: list[FlowchartEdge]
```

注意：代码里建议用 `source` / `target`，比 `from` / `to` 更适合 Python，因为 `from` 是 Python 关键字。

## 4. 后端模块设计

建议目录：

```text
agent_program/backend/app/
├── main.py
├── models.py
├── parser_agent.py
├── layout_engine.py
├── renderers/
│   ├── drawio_renderer.py
│   └── pptx_renderer.py
├── storage.py
└── config.py
```

模块职责：

```text
models.py：定义 FlowchartSpec / 请求响应模型
parser_agent.py：调用 LLM，把文字转成 FlowchartSpec
layout_engine.py：给节点计算 x/y 坐标
drawio_renderer.py：把布局后的结构生成 .drawio
pptx_renderer.py：把布局后的结构生成 .pptx
storage.py：保存文件和生成记录
main.py：FastAPI 接口入口
```

## 5. 核心接口设计

第一版接口：

```http
POST /flowcharts
```

请求：

```json
{
  "text": "用户输入账号密码，系统校验，成功进入首页，失败提示错误。",
  "output_format": "drawio"
}
```

响应：

```json
{
  "flowchart_id": "fc_...",
  "title": "用户登录流程",
  "output_format": "drawio",
  "file_path": "outputs/fc_.../flowchart.drawio",
  "download_url": "/flowcharts/fc_.../download",
  "nodes_count": 5,
  "edges_count": 4
}
```

下载接口：

```http
GET /flowcharts/{flowchart_id}/download
```

历史接口：

```http
GET /flowcharts
GET /flowcharts/{flowchart_id}
```

## 6. Agent Pipeline

第一版固定流程：

```text
1. 接收用户文本
2. LLM 生成 FlowchartSpec JSON
3. Pydantic 校验
4. 如果校验失败，后续可以加 repair
5. layout_engine 生成坐标
6. renderer 生成文件
7. storage 保存文件和元数据
8. API 返回结果
```

第一版暂不做自由循环。

后续可以加入：

```text
1. schema 校验失败 -> LLM repair
2. 用户继续修改 -> 基于旧 FlowchartSpec 修改
3. 图片输入 -> 视觉模型生成 FlowchartSpec
```

## 7. 布局策略

MVP 使用简单垂直布局。

例如：

```text
start
  |
process
  |
decision
 /      \
yes     no
```

第一版可以先按节点顺序纵向排列：

```text
x = 固定
y = index * 间距
```

遇到 decision 节点时，再做简单左右分支。

不要一开始追求复杂自动布局。

## 8. 文件生成策略

draw.io：

```text
生成 .drawio XML 文件。
节点对应 mxCell vertex。
连线对应 mxCell edge。
```

PPTX：

```text
使用 python-pptx。
start/end 用圆角矩形或椭圆。
process 用矩形。
decision 用菱形。
edge 用连接线或箭头。
```

## 9. 主要风险

```text
1. LLM 输出 JSON 不稳定
2. 自动布局不好看
3. draw.io XML 细节需要调试
4. PPTX 连接线可能不够智能
5. 图片输入难度较高，放到第二阶段
```

控制方式：

```text
1. Pydantic 严格校验
2. prompt 明确 schema
3. 先支持有限节点类型
4. 先做简单布局
5. 每一步都保存中间 JSON，方便调试
```

