import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import {
  ArrowDownToLine,
  ArrowUp,
  Clock3,
  FileOutput,
  GitBranch,
  Menu,
  PanelLeftClose,
  Plus,
  RefreshCw,
  Sparkles,
  X,
} from 'lucide-react'
import { createFlowchart, getDownloadUrl, listFlowcharts } from './api'
import type { Flowchart } from './types'
import './App.css'


// 将 ISO 时间转换成适合历史列表展示的本地时间。
function formatCreatedAt(value: string): string {
  return new Intl.DateTimeFormat('zh-CN', {
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(value))
}


function App() {
  const [description, setDescription] = useState('')
  const [history, setHistory] = useState<Flowchart[]>([])
  const [selectedFlowchart, setSelectedFlowchart] = useState<Flowchart | null>(null)
  const [isHistoryLoading, setIsHistoryLoading] = useState(true)
  const [isGenerating, setIsGenerating] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [isSidebarOpen, setIsSidebarOpen] = useState(false)

  // 页面首次打开时，从 FastAPI 获取已有流程图记录。
  useEffect(() => {
    void loadHistory()
  }, [])

  // 重新读取历史记录，并处理后端暂未启动的情况。
  async function loadHistory() {
    setIsHistoryLoading(true)
    try {
      const items = await listFlowcharts()
      setHistory(items)
      setError(null)
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : '无法读取历史记录')
    } finally {
      setIsHistoryLoading(false)
    }
  }

  // 提交用户描述，等待 Workflow Agent 生成可编辑流程图。
  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!description.trim() || isGenerating) return

    setIsGenerating(true)
    setError(null)
    try {
      const flowchart = await createFlowchart(description.trim(), 'drawio')
      setSelectedFlowchart(flowchart)
      setHistory((current) => [
        flowchart,
        ...current.filter((item) => item.flowchart_id !== flowchart.flowchart_id),
      ])
      setDescription('')
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : '流程图生成失败')
    } finally {
      setIsGenerating(false)
    }
  }

  // 清空当前结果和输入，开始一次新的生成任务。
  function startNewFlowchart() {
    setSelectedFlowchart(null)
    setDescription('')
    setError(null)
    setIsSidebarOpen(false)
  }

  return (
    <div className="app-shell">
      <aside className={`sidebar ${isSidebarOpen ? 'sidebar--open' : ''}`}>
        <div className="brand-row">
          <div className="brand-mark" aria-hidden="true">
            <GitBranch size={18} strokeWidth={2.2} />
          </div>
          <div>
            <strong>Flowchart Agent</strong>
            <span>可编辑流程图生成器</span>
          </div>
          <button
            className="icon-button sidebar-close"
            type="button"
            aria-label="关闭历史记录"
            onClick={() => setIsSidebarOpen(false)}
          >
            <PanelLeftClose size={18} />
          </button>
        </div>

        <button className="new-flowchart-button" type="button" onClick={startNewFlowchart}>
          <Plus size={17} />
          新建流程图
        </button>

        <div className="history-heading">
          <span>最近生成</span>
          <button
            className="icon-button"
            type="button"
            aria-label="刷新历史记录"
            title="刷新历史记录"
            onClick={() => void loadHistory()}
          >
            <RefreshCw size={15} className={isHistoryLoading ? 'spin' : ''} />
          </button>
        </div>

        <nav className="history-list" aria-label="历史流程图">
          {isHistoryLoading && history.length === 0 ? (
            <div className="history-empty">正在读取记录...</div>
          ) : history.length === 0 ? (
            <div className="history-empty">还没有生成记录</div>
          ) : (
            history.map((item) => (
              <button
                className={`history-item ${selectedFlowchart?.flowchart_id === item.flowchart_id ? 'history-item--active' : ''}`}
                type="button"
                key={item.flowchart_id}
                onClick={() => {
                  setSelectedFlowchart(item)
                  setIsSidebarOpen(false)
                }}
              >
                <span className="history-item__icon"><GitBranch size={15} /></span>
                <span className="history-item__content">
                  <strong>{item.title}</strong>
                  <small><Clock3 size={12} />{formatCreatedAt(item.created_at)}</small>
                </span>
              </button>
            ))
          )}
        </nav>

        <div className="sidebar-footer">
          <span className="status-dot" />
          FastAPI · Workflow Agent
        </div>
      </aside>

      {isSidebarOpen && (
        <button
          className="sidebar-backdrop"
          type="button"
          aria-label="关闭历史记录"
          onClick={() => setIsSidebarOpen(false)}
        />
      )}

      <main className="workspace">
        <header className="topbar">
          <button
            className="icon-button mobile-menu"
            type="button"
            aria-label="打开历史记录"
            onClick={() => setIsSidebarOpen(true)}
          >
            <Menu size={19} />
          </button>
          <div>
            <strong>{selectedFlowchart?.title ?? '创建流程图'}</strong>
            <span>{selectedFlowchart ? '已生成可编辑文件' : '文字转 draw.io'}</span>
          </div>
          <span className="workflow-label">
            <Sparkles size={14} />
            Agent Workflow
          </span>
        </header>

        <section className="canvas-area">
          <div className="content-column">
            {selectedFlowchart ? (
              <article className="result-panel">
                <div className="result-icon"><FileOutput size={26} /></div>
                <p className="eyebrow">生成完成</p>
                <h1>{selectedFlowchart.title}</h1>
                <p className="result-summary">
                  共 {selectedFlowchart.nodes_count} 个节点、{selectedFlowchart.edges_count} 条连线，
                  已生成可继续编辑的 draw.io 文件。
                </p>
                <a className="download-button" href={getDownloadUrl(selectedFlowchart.download_url)}>
                  <ArrowDownToLine size={17} />
                  下载 draw.io 文件
                </a>
              </article>
            ) : (
              <div className="empty-state">
                <div className="empty-state__icon"><GitBranch size={30} /></div>
                <p className="eyebrow">Flowchart Agent</p>
                <h1>描述流程，生成可编辑流程图</h1>
                <p>Agent 会依次理解业务步骤、提取节点与连线、完成布局，并导出 draw.io 文件。</p>
                <div className="workflow-steps" aria-label="生成工作流">
                  <span>理解描述</span><i />
                  <span>结构化</span><i />
                  <span>自动布局</span><i />
                  <span>导出文件</span>
                </div>
              </div>
            )}

            {error && (
              <div className="error-message" role="alert">
                <span>{error}</span>
                <button type="button" aria-label="关闭错误提示" onClick={() => setError(null)}>
                  <X size={15} />
                </button>
              </div>
            )}
          </div>
        </section>

        <div className="composer-wrap">
          <form className="composer" onSubmit={handleSubmit}>
            <textarea
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="描述一个流程，例如：用户提交退款申请，客服审核后..."
              rows={4}
              maxLength={4000}
              aria-label="流程描述"
            />
            <div className="composer-footer">
              <div className="format-control" aria-label="输出格式">
                <button className="format-control__active" type="button">draw.io</button>
                <button type="button" disabled title="即将支持">PPTX</button>
              </div>
              <div className="composer-actions">
                <span>{description.length}/4000</span>
                <button
                  className="submit-button"
                  type="submit"
                  disabled={!description.trim() || isGenerating}
                  aria-label="生成流程图"
                >
                  {isGenerating ? <RefreshCw size={18} className="spin" /> : <ArrowUp size={18} />}
                </button>
              </div>
            </div>
          </form>
          <p className="composer-note">生成结果可能需要人工确认，重要流程请检查节点与连线。</p>
        </div>
      </main>
    </div>
  )
}

export default App
