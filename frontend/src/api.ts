import type { ErrorResponse, Flowchart, OutputFormat } from './types'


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


// 将后端返回的相对下载路径转换成浏览器可访问的完整地址。
export function getDownloadUrl(downloadUrl: string): string {
  return `${API_BASE_URL}${downloadUrl}`
}
