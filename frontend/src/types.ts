export type OutputFormat = 'drawio' | 'pptx'


export interface Flowchart {
  flowchart_id: string
  title: string
  output_format: OutputFormat
  download_url: string
  created_at: string
  nodes_count: number
  edges_count: number
}


export interface ErrorResponse {
  error: {
    code: string
    message: string
    details?: unknown
  }
}
