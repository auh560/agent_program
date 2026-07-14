# Flowchart Agent MVP Tasks

## 1. MVP 目标

第一版 MVP 目标：

```text
用户输入一段流程描述，系统生成一个可编辑的 draw.io 文件。
```

验收标准：

```text
1. 用户可以通过 API 提交文字
2. 后端可以调用 LLM 生成 FlowchartSpec
3. FlowchartSpec 可以通过 Pydantic 校验
4. 系统可以生成 .drawio 文件
5. 生成的 .drawio 文件可以用 diagrams.net 打开并编辑
```

## 2. 开发阶段

### 阶段 0：项目骨架

任务：

```text
1. 创建 backend/app 目录
2. 创建 models.py
3. 创建 parser_agent.py
4. 创建 layout_engine.py
5. 创建 renderers/drawio_renderer.py
6. 创建 storage.py
7. 创建 main.py
```

产出：

```text
后端项目基础结构。
```

### 阶段 1：定义 FlowchartSpec

任务：

```text
1. 定义 FlowchartNode
2. 定义 FlowchartEdge
3. 定义 FlowchartSpec
4. 写一个示例 FlowchartSpec
5. 验证 Pydantic 校验效果
```

产出：

```text
稳定的数据结构。
```

### 阶段 2：文字转 FlowchartSpec

任务：

```text
1. 编写 system prompt
2. 调用现有 LLM API
3. 要求模型只输出 JSON
4. json.loads 解析
5. FlowchartSpec.model_validate 校验
```

产出：

```text
parse_flowchart(text) -> FlowchartSpec
```

### 阶段 3：自动布局

任务：

```text
1. 定义 LayoutNode
2. 为每个节点分配 x/y
3. 第一版先做纵向布局
4. 后续再处理 decision 分支
```

产出：

```text
layout_flowchart(spec) -> LayoutedFlowchart
```

### 阶段 4：生成 draw.io

任务：

```text
1. 研究最小 draw.io XML
2. 把节点渲染为 mxCell
3. 把边渲染为 mxCell
4. 保存为 .drawio
5. 手动用 diagrams.net 打开验证
```

产出：

```text
render_drawio(layouted_flowchart, output_path)
```

### 阶段 5：FastAPI 接口

任务：

```text
1. POST /flowcharts
2. GET /flowcharts
3. GET /flowcharts/{flowchart_id}
4. GET /flowcharts/{flowchart_id}/download
```

第一版可以先只做：

```text
POST /flowcharts
GET /flowcharts/{flowchart_id}/download
```

产出：

```text
可以通过接口生成并下载 draw.io 文件。
```

### 阶段 6：前端页面

任务：

```text
1. React + Vite 初始化
2. 输入框
3. 输出格式选择
4. 生成按钮
5. 显示生成结果
6. 下载按钮
```

产出：

```text
网页端可用 MVP。
```

## 3. MVP 后续扩展

MVP 跑通后再做：

```text
1. PPTX 导出
2. 历史记录页面
3. 用户继续修改流程图
4. 图片输入
5. 更好的自动布局
```

## 4. 暂不做清单

第一阶段暂不做：

```text
1. Visio
2. 用户登录
3. 多人协作
4. 在线拖拽编辑
5. 图片输入
6. 复杂泳道图
7. 云端部署
```

## 5. 第一周建议安排

Day 1：

```text
复习现有 Agent 学习代码
确认项目规划文档
```

Day 2：

```text
搭建 backend/app
定义 FlowchartSpec
写示例数据
```

Day 3：

```text
实现 parser_agent.py
完成文字 -> FlowchartSpec
```

Day 4：

```text
实现 layout_engine.py
完成简单纵向布局
```

Day 5：

```text
实现 drawio_renderer.py
生成第一个 .drawio 文件
```

Day 6：

```text
实现 POST /flowcharts
实现下载接口
```

Day 7：

```text
简单前端页面
完成文字输入到文件下载的闭环
```

