import type {
  Conversation,
  ConversationExport,
  ConversationSummary,
  ErrorResponse,
  Flowchart,
  OutputFormat,
} from './types'


const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000'


// 统一发送 API 请求，并将后端错误结构转换成前端异常。
async function request<T>(path: string, options?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, options)
  } catch {
    throw new Error('无法连接后端服务，请确认 FastAPI 已启动')
  }

  if (!response.ok) {
    const body = await response.json().catch(() => null) as ErrorResponse | null
    throw new Error(body?.error.message ?? `请求失败（HTTP ${response.status}）`)
  }

  return response.json() as Promise<T>
}


// 获取全部历史流程图。
export function listFlowcharts(): Promise<Flowchart[]> {
  return request<Flowchart[]>('/flowcharts')
}


// 提交文字描述并生成流程图。
export function createFlowchart(text: string, outputFormat: OutputFormat): Promise<Flowchart> {
  return request<Flowchart>('/flowcharts', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, output_format: outputFormat }),
  })
}


// 上传清晰流程图图片，并按用户选择的格式生成可编辑文件。
export function createFlowchartFromImage(
  image: File,
  outputFormat: OutputFormat,
): Promise<Flowchart> {
  const formData = new FormData()
  formData.append('image', image)
  formData.append('output_format', outputFormat)

  return request<Flowchart>('/flowcharts/from-image', {
    method: 'POST',
    body: formData,
  })
}


// 将后端返回的相对下载路径转换成浏览器可访问的完整地址。
export function getDownloadUrl(downloadUrl: string): string {
  return `${API_BASE_URL}${downloadUrl}`
}


// 创建一个空会话；首条消息会在随后单独提交。
export function createConversation(title: string): Promise<Conversation> {
  return request<Conversation>('/conversations', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  })
}


// 获取最近更新的会话摘要。
export function listConversations(): Promise<ConversationSummary[]> {
  return request<ConversationSummary[]>('/conversations')
}


// 获取一个会话的完整消息和版本信息。
export function getConversation(conversationId: string): Promise<Conversation> {
  return request<Conversation>(`/conversations/${conversationId}`)
}


// 统一提交文字或图片消息；图片只用于会话的首次生成。
export function sendConversationMessage(
  conversationId: string,
  text: string,
  image?: File | null,
): Promise<Conversation> {
  const formData = new FormData()
  if (text) formData.append('text', text)
  if (image) formData.append('image', image)

  return request<Conversation>(`/conversations/${conversationId}/messages`, {
    method: 'POST',
    body: formData,
  })
}


// 将当前或指定历史版本渲染为可下载文件。
export function createConversationExport(
  conversationId: string,
  outputFormat: OutputFormat,
  revisionNumber: number,
): Promise<ConversationExport> {
  return request<ConversationExport>(`/conversations/${conversationId}/exports`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      output_format: outputFormat,
      revision_number: revisionNumber,
    }),
  })
}


// 将后端返回的资源相对路径转换成完整 URL。
export function getApiUrl(path: string): string {
  return `${API_BASE_URL}${path}`
}
