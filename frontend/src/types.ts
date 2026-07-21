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


export type MessageRole = 'user' | 'assistant'
export type MessageInputType = 'text' | 'image'
export type RevisionSource = 'text' | 'image' | 'edit' | 'restore'


export interface ConversationMessage {
  message_id: string
  role: MessageRole
  input_type: MessageInputType
  content: string
  created_at: string
  revision_number: number | null
}


export interface FlowchartRevision {
  revision_number: number
  parent_revision_number: number | null
  source: RevisionSource
  source_message_id: string
  created_at: string
  nodes_count: number
  edges_count: number
  preview_url: string
}


export interface Conversation {
  conversation_id: string
  title: string
  created_at: string
  updated_at: string
  current_revision: number | null
  current_preview_url: string | null
  messages: ConversationMessage[]
  revisions: FlowchartRevision[]
}


export interface ConversationSummary {
  conversation_id: string
  title: string
  created_at: string
  updated_at: string
  current_revision: number | null
}


export interface ConversationExport {
  conversation_id: string
  revision_number: number
  output_format: OutputFormat
  download_url: string
}
