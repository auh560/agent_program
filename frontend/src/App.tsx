import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import {
  ArrowDownToLine,
  ArrowUp,
  Bot,
  Check,
  Clock3,
  FileImage,
  FileOutput,
  GitBranch,
  ImagePlus,
  Menu,
  MessageSquareText,
  PanelLeftClose,
  Plus,
  RefreshCw,
  Sparkles,
  UserRound,
  X,
} from 'lucide-react'
import {
  createConversation,
  createConversationExport,
  getApiUrl,
  getConversation,
  listConversations,
  sendConversationMessage,
} from './api'
import type {
  Conversation,
  ConversationSummary,
  FlowchartRevision,
  OutputFormat,
} from './types'
import './App.css'


type MobileView = 'chat' | 'preview'


function formatDateTime(value: string): string {
  return new Intl.DateTimeFormat('zh-CN', {
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(value))
}


function buildConversationTitle(text: string, image: File | null): string {
  const normalizedText = text.trim()
  if (normalizedText) {
    return normalizedText.length > 28
      ? `${normalizedText.slice(0, 28)}…`
      : normalizedText
  }
  return image ? `图片流程图：${image.name}` : '新流程图'
}


function App() {
  const [conversations, setConversations] = useState<ConversationSummary[]>([])
  const [conversation, setConversation] = useState<Conversation | null>(null)
  const [selectedRevision, setSelectedRevision] = useState<number | null>(null)
  const [messageText, setMessageText] = useState('')
  const [imageFile, setImageFile] = useState<File | null>(null)
  const [imagePreviewUrl, setImagePreviewUrl] = useState<string | null>(null)
  const [isSidebarOpen, setIsSidebarOpen] = useState(false)
  const [isHistoryLoading, setIsHistoryLoading] = useState(true)
  const [isConversationLoading, setIsConversationLoading] = useState(false)
  const [isSending, setIsSending] = useState(false)
  const [exportingFormat, setExportingFormat] = useState<OutputFormat | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [mobileView, setMobileView] = useState<MobileView>('chat')
  const fileInputRef = useRef<HTMLInputElement>(null)
  const messagesEndRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!imageFile) {
      setImagePreviewUrl(null)
      return
    }

    const previewUrl = URL.createObjectURL(imageFile)
    setImagePreviewUrl(previewUrl)
    return () => URL.revokeObjectURL(previewUrl)
  }, [imageFile])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [conversation?.messages.length, isSending])

  const openConversation = useCallback(async (conversationId: string) => {
    setIsConversationLoading(true)
    setError(null)
    try {
      const result = await getConversation(conversationId)
      setConversation(result)
      setSelectedRevision(result.current_revision)
      setIsSidebarOpen(false)
      setMobileView('chat')
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : '无法打开会话')
    } finally {
      setIsConversationLoading(false)
    }
  }, [])

  const refreshConversations = useCallback(async (selectLatest = false) => {
    setIsHistoryLoading(true)
    try {
      const items = await listConversations()
      setConversations(items)
      if (selectLatest && items.length > 0) {
        await openConversation(items[0].conversation_id)
      }
      setError(null)
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : '无法读取会话记录')
    } finally {
      setIsHistoryLoading(false)
    }
  }, [openConversation])

  useEffect(() => {
    void refreshConversations(true)
  }, [refreshConversations])

  function startNewConversation() {
    setConversation(null)
    setSelectedRevision(null)
    setMessageText('')
    setImageFile(null)
    setError(null)
    setIsSidebarOpen(false)
    setMobileView('chat')
  }

  function handleImageChange(file: File | null) {
    if (!file) return
    if (!['image/png', 'image/jpeg'].includes(file.type)) {
      setError('只支持 PNG、JPG 和 JPEG 图片')
      return
    }
    if (file.size > 10 * 1024 * 1024) {
      setError('图片大小不能超过 10 MB')
      return
    }

    setImageFile(file)
    setError(null)
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSending || (!messageText.trim() && !imageFile)) return

    setIsSending(true)
    setError(null)
    try {
      let activeConversation = conversation
      if (!activeConversation) {
        activeConversation = await createConversation(
          buildConversationTitle(messageText, imageFile),
        )
        setConversation(activeConversation)
      }

      const updatedConversation = await sendConversationMessage(
        activeConversation.conversation_id,
        messageText.trim(),
        imageFile,
      )
      setConversation(updatedConversation)
      setSelectedRevision(updatedConversation.current_revision)
      setMessageText('')
      setImageFile(null)
      setMobileView('preview')
      await refreshConversations()
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : '消息处理失败')
    } finally {
      setIsSending(false)
    }
  }

  async function handleExport(outputFormat: OutputFormat) {
    if (!conversation || selectedRevision === null || exportingFormat) return

    setExportingFormat(outputFormat)
    setError(null)
    try {
      const result = await createConversationExport(
        conversation.conversation_id,
        outputFormat,
        selectedRevision,
      )
      const link = document.createElement('a')
      link.href = getApiUrl(result.download_url)
      link.download = ''
      document.body.appendChild(link)
      link.click()
      link.remove()
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : '文件导出失败')
    } finally {
      setExportingFormat(null)
    }
  }

  const activeRevision: FlowchartRevision | null = conversation?.revisions.find(
    (revision) => revision.revision_number === selectedRevision,
  ) ?? null
  const previewUrl = activeRevision ? getApiUrl(activeRevision.preview_url) : null
  const canAttachImage = !conversation?.current_revision
  const canSubmit = Boolean(messageText.trim() || imageFile) && !isSending

  return (
    <div className="app-shell">
      <aside className={`sidebar ${isSidebarOpen ? 'sidebar--open' : ''}`}>
        <div className="brand-row">
          <div className="brand-mark" aria-hidden="true">
            <GitBranch size={18} strokeWidth={2.2} />
          </div>
          <div>
            <strong>Flowchart Agent</strong>
            <span>会话式可编辑流程图</span>
          </div>
          <button
            className="icon-button sidebar-close"
            type="button"
            aria-label="关闭会话列表"
            onClick={() => setIsSidebarOpen(false)}
          >
            <PanelLeftClose size={18} />
          </button>
        </div>

        <button
          className="new-conversation-button"
          type="button"
          onClick={startNewConversation}
        >
          <Plus size={17} />
          新建流程图
        </button>

        <div className="history-heading">
          <span>最近会话</span>
          <button
            className="icon-button"
            type="button"
            title="刷新会话"
            aria-label="刷新会话"
            onClick={() => void refreshConversations()}
          >
            <RefreshCw size={15} className={isHistoryLoading ? 'spin' : ''} />
          </button>
        </div>

        <nav className="history-list" aria-label="流程图会话列表">
          {isHistoryLoading && conversations.length === 0 ? (
            <div className="history-empty">正在读取会话...</div>
          ) : conversations.length === 0 ? (
            <div className="history-empty">还没有会话记录</div>
          ) : (
            conversations.map((item) => (
              <button
                className={`history-item ${
                  conversation?.conversation_id === item.conversation_id
                    ? 'history-item--active'
                    : ''
                }`}
                type="button"
                key={item.conversation_id}
                onClick={() => void openConversation(item.conversation_id)}
              >
                <span className="history-item__icon">
                  <GitBranch size={15} />
                </span>
                <span className="history-item__content">
                  <strong>{item.title}</strong>
                  <small>
                    <Clock3 size={12} />
                    {formatDateTime(item.updated_at)}
                    {item.current_revision ? ` · v${item.current_revision}` : ''}
                  </small>
                </span>
              </button>
            ))
          )}
        </nav>

        <div className="sidebar-footer">
          <span className="status-dot" />
          FastAPI · React · LLM Workflow
        </div>
      </aside>

      {isSidebarOpen && (
        <button
          className="sidebar-backdrop"
          type="button"
          aria-label="关闭会话列表"
          onClick={() => setIsSidebarOpen(false)}
        />
      )}

      <main className="workspace">
        <header className="topbar">
          <button
            className="icon-button mobile-menu"
            type="button"
            aria-label="打开会话列表"
            onClick={() => setIsSidebarOpen(true)}
          >
            <Menu size={19} />
          </button>
          <div className="topbar-title">
            <strong>{conversation?.title ?? '新建流程图'}</strong>
            <span>
              {conversation?.current_revision
                ? `当前版本 v${conversation.current_revision}`
                : '输入文字或上传清晰流程图图片'}
            </span>
          </div>
          <span className="workflow-label">
            <Sparkles size={14} />
            Controlled Workflow
          </span>
        </header>

        <div className="mobile-view-toggle" aria-label="移动端视图">
          <button
            type="button"
            className={mobileView === 'chat' ? 'active' : ''}
            onClick={() => setMobileView('chat')}
          >
            <MessageSquareText size={15} />
            对话
          </button>
          <button
            type="button"
            className={mobileView === 'preview' ? 'active' : ''}
            onClick={() => setMobileView('preview')}
          >
            <GitBranch size={15} />
            预览
          </button>
        </div>

        {error && (
          <div className="error-banner" role="alert">
            <span>{error}</span>
            <button type="button" aria-label="关闭错误提示" onClick={() => setError(null)}>
              <X size={15} />
            </button>
          </div>
        )}

        <div className="workbench">
          <section
            className={`chat-panel ${mobileView === 'preview' ? 'mobile-hidden' : ''}`}
            aria-label="流程图对话"
          >
            <div className="panel-heading">
              <div>
                <strong>对话</strong>
                <span>描述流程或继续提出修改要求</span>
              </div>
            </div>

            <div className="messages">
              {isConversationLoading ? (
                <div className="panel-loading">
                  <RefreshCw size={20} className="spin" />
                  正在加载会话
                </div>
              ) : !conversation || conversation.messages.length === 0 ? (
                <div className="chat-empty">
                  <div className="chat-empty__icon">
                    <GitBranch size={26} />
                  </div>
                  <strong>从一个流程开始</strong>
                  <p>输入流程描述，或上传一张清晰流程图。生成后可以继续用自然语言修改。</p>
                  <div className="prompt-examples">
                    {[
                      '生成一个订单库存处理流程',
                      '生成一个请假审批流程，未通过时退回修改',
                    ].map((example) => (
                      <button
                        key={example}
                        type="button"
                        onClick={() => setMessageText(example)}
                      >
                        {example}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                conversation.messages.map((message) => (
                  <article
                    className={`message message--${message.role}`}
                    key={message.message_id}
                  >
                    <div className="message-avatar" aria-hidden="true">
                      {message.role === 'assistant'
                        ? <Bot size={17} />
                        : <UserRound size={17} />}
                    </div>
                    <div className="message-content">
                      <div className="message-meta">
                        <strong>{message.role === 'assistant' ? 'Flowchart Agent' : '你'}</strong>
                        {message.input_type === 'image' && (
                          <span><FileImage size={12} />图片输入</span>
                        )}
                        {message.revision_number && (
                          <span><Check size={12} />v{message.revision_number}</span>
                        )}
                      </div>
                      <p>{message.content}</p>
                    </div>
                  </article>
                ))
              )}

              {isSending && (
                <article className="message message--assistant">
                  <div className="message-avatar" aria-hidden="true">
                    <Bot size={17} />
                  </div>
                  <div className="message-content">
                    <div className="message-meta"><strong>Flowchart Agent</strong></div>
                    <p className="thinking"><i /><i /><i /></p>
                  </div>
                </article>
              )}
              <div ref={messagesEndRef} />
            </div>

            <div className="composer-wrap">
              {imageFile && (
                <div className="attachment-preview">
                  {imagePreviewUrl && <img src={imagePreviewUrl} alt="待上传流程图" />}
                  <div>
                    <strong>{imageFile.name}</strong>
                    <span>{Math.ceil(imageFile.size / 1024)} KB</span>
                  </div>
                  <button
                    type="button"
                    aria-label="移除图片"
                    onClick={() => setImageFile(null)}
                  >
                    <X size={15} />
                  </button>
                </div>
              )}

              <form className="composer" onSubmit={handleSubmit}>
                <textarea
                  value={messageText}
                  onChange={(event) => setMessageText(event.target.value)}
                  placeholder={
                    conversation?.current_revision
                      ? '继续修改，例如：把“创建订单”改成“创建订单并锁定库存”'
                      : '描述要生成的流程，或附加一张流程图图片'
                  }
                  rows={3}
                  maxLength={4000}
                  aria-label="发送给 Flowchart Agent 的消息"
                />
                <div className="composer-footer">
                  <div>
                    <input
                      ref={fileInputRef}
                      className="visually-hidden"
                      type="file"
                      accept="image/png,image/jpeg"
                      disabled={!canAttachImage}
                      onChange={(event) => {
                        handleImageChange(event.target.files?.[0] ?? null)
                        event.currentTarget.value = ''
                      }}
                    />
                    <button
                      className="composer-tool"
                      type="button"
                      disabled={!canAttachImage}
                      title={
                        canAttachImage
                          ? '添加流程图图片'
                          : '已有流程图后请使用文字继续修改'
                      }
                      aria-label="添加流程图图片"
                      onClick={() => fileInputRef.current?.click()}
                    >
                      <ImagePlus size={18} />
                    </button>
                    <span className="character-count">{messageText.length}/4000</span>
                  </div>
                  <button
                    className="submit-button"
                    type="submit"
                    disabled={!canSubmit}
                    aria-label="发送消息"
                  >
                    {isSending
                      ? <RefreshCw size={17} className="spin" />
                      : <ArrowUp size={17} />}
                  </button>
                </div>
              </form>
            </div>
          </section>

          <section
            className={`preview-panel ${mobileView === 'chat' ? 'mobile-hidden' : ''}`}
            aria-label="流程图预览"
          >
            <div className="panel-heading preview-heading">
              <div>
                <strong>流程图预览</strong>
                <span>
                  {activeRevision
                    ? `${activeRevision.nodes_count} 个节点 · ${activeRevision.edges_count} 条连线`
                    : '生成后可在这里检查结果'}
                </span>
              </div>

              <div className="preview-actions">
                <label className="revision-select">
                  <span>版本</span>
                  <select
                    value={selectedRevision ?? ''}
                    disabled={!conversation?.revisions.length}
                    onChange={(event) => setSelectedRevision(Number(event.target.value))}
                  >
                    {conversation?.revisions.map((revision) => (
                      <option
                        key={revision.revision_number}
                        value={revision.revision_number}
                      >
                        v{revision.revision_number}
                        {revision.revision_number === conversation.current_revision
                          ? '（当前）'
                          : ''}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  className="export-button"
                  type="button"
                  disabled={!activeRevision || exportingFormat !== null}
                  onClick={() => void handleExport('drawio')}
                >
                  {exportingFormat === 'drawio'
                    ? <RefreshCw size={15} className="spin" />
                    : <ArrowDownToLine size={15} />}
                  Draw.io
                </button>
                <button
                  className="export-button"
                  type="button"
                  disabled={!activeRevision || exportingFormat !== null}
                  onClick={() => void handleExport('pptx')}
                >
                  {exportingFormat === 'pptx'
                    ? <RefreshCw size={15} className="spin" />
                    : <FileOutput size={15} />}
                  PPTX
                </button>
              </div>
            </div>

            <div className="preview-canvas">
              {previewUrl ? (
                <img
                  key={previewUrl}
                  src={previewUrl}
                  alt={`${conversation?.title ?? '流程图'} v${selectedRevision ?? ''}`}
                />
              ) : (
                <div className="preview-empty">
                  <GitBranch size={34} />
                  <strong>暂无预览</strong>
                  <span>发送第一条消息后会生成 SVG 预览</span>
                </div>
              )}
            </div>
          </section>
        </div>
      </main>
    </div>
  )
}

export default App
