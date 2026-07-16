'use client'

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { CSSProperties, KeyboardEvent } from 'react'
import {
  Alert,
  Avatar,
  Button,
  Empty,
  Layout,
  Popconfirm,
  Skeleton,
  Spin,
  Tag,
  Typography,
  message,
  Input,
} from 'antd'
import {
  DeleteOutlined,
  MessageOutlined,
  PlusOutlined,
  RobotOutlined,
  UserOutlined,
} from '@ant-design/icons'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

import {
  acceptKnowledgeSuggestion,
  deleteAgentConversation,
  getAgentConversationHistory,
  getAgentConversations,
  getKnowledgeSuggestions,
  rejectKnowledgeSuggestion,
} from '@/lib/api/private'
import { normalizeInlineTable } from '@/lib/markdown/normalize'
import type {
  AgentConversation,
  AgentHistoryMessage,
  KnowledgeSuggestion,
  KnowledgeSuggestionType,
} from '@/lib/api/private'
import { ApiError } from '@/lib/api/client'
import { readAdminAuthCookie, useAuthStore } from '@/lib/stores/auth'

const { Sider, Content } = Layout
const AGENT_BASE = process.env.NEXT_PUBLIC_AGENT_SERVICE_URL ?? 'http://localhost:8000'
const HISTORY_PAGE_SIZE = 100
const PENDING_RUN_STORAGE_KEY = 'ai-coach-pending-run-v1'

const SUGGESTION_TYPE_LABELS: Record<KnowledgeSuggestionType, string> = {
  weakness: '卡点',
  resource: '资料',
  context_update: '更新学习画像',
  edge: '关联',
  goal_update: '更新学习目标',
  plan_update: '新增学习计划',
}

const SUGGESTION_TYPE_COLORS: Record<KnowledgeSuggestionType, string> = {
  weakness: 'orange',
  resource: 'blue',
  context_update: 'purple',
  edge: 'cyan',
  goal_update: 'green',
  plan_update: 'geekblue',
}

type ChatMessageStatus = 'idle' | 'sending' | 'streaming' | 'done' | 'error'

interface ChatMessage {
  id: number | string
  role: 'user' | 'assistant' | 'system' | 'tool'
  content: string
  createdAt?: string
  status?: ChatMessageStatus
  errorMessage?: string
}

interface PendingChatRun {
  runId: string
  conversationId: number
  lastSeq: number
}

interface ChatStreamEvent {
  type?: string
  run_id?: string
  seq?: number
  content?: string
  conversation_id?: number
  user_message_id?: number
  id?: string
  name?: string
  result?: unknown
  retryable?: boolean
}

const siderStyle: CSSProperties = {
  background: '#fafafa',
  padding: 16,
  borderRight: '1px solid #f0f0f0',
  display: 'flex',
  flexDirection: 'column',
}

function formatConversationTime(value?: string) {
  if (!value) return ''

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''

  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
}

function getAuthToken() {
  return useAuthStore.getState().token || readAdminAuthCookie() || ''
}

function readPendingChatRun(): PendingChatRun | null {
  if (typeof window === 'undefined') return null

  try {
    const raw = window.localStorage.getItem(PENDING_RUN_STORAGE_KEY)
    if (!raw) return null

    const parsed = JSON.parse(raw) as Partial<PendingChatRun>
    if (
      typeof parsed.runId === 'string'
      && parsed.runId
      && typeof parsed.conversationId === 'number'
      && Number.isFinite(parsed.conversationId)
    ) {
      return {
        runId: parsed.runId,
        conversationId: parsed.conversationId,
        lastSeq: typeof parsed.lastSeq === 'number' && Number.isFinite(parsed.lastSeq) ? parsed.lastSeq : 0,
      }
    }
  } catch {
    return null
  }

  return null
}

function writePendingChatRun(run: PendingChatRun) {
  if (typeof window === 'undefined') return
  window.localStorage.setItem(PENDING_RUN_STORAGE_KEY, JSON.stringify(run))
}

function clearPendingChatRun() {
  if (typeof window === 'undefined') return
  window.localStorage.removeItem(PENDING_RUN_STORAGE_KEY)
}

async function readSseStream(
  response: Response,
  onData: (event: ChatStreamEvent) => void | Promise<void>,
) {
  if (!response.ok || !response.body) {
    throw new Error(`HTTP ${response.status}`)
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  const consumeLine = async (line: string) => {
    if (!line.startsWith('data:')) return

    const payload = line.slice(5).trim()
    if (!payload) return

    const data = JSON.parse(payload) as ChatStreamEvent
    await onData(data)
  }

  while (true) {
    const { done, value } = await reader.read()
    if (done) break

    buffer += decoder.decode(value, { stream: true })
    const lines = buffer.split(/\r?\n/)
    buffer = lines.pop() ?? ''

    for (const line of lines) {
      await consumeLine(line)
    }
  }

  if (buffer.trim()) {
    await consumeLine(buffer.trim())
  }
}

function extractSuggestionToolError(result: unknown): string | null {
  const readError = (value: unknown): string | null => {
    if (!value || typeof value !== 'object') return null

    const maybeError = (value as { error?: unknown }).error
    if (typeof maybeError === 'string' && maybeError.trim()) {
      return maybeError.includes('相同建议已存在') ? null : maybeError
    }

    const nested = (value as { result?: unknown }).result
    return nested ? readError(nested) : null
  }

  if (Array.isArray(result)) {
    for (const item of result) {
      const error = readError(item)
      if (error) return error
    }
    return null
  }

  return readError(result)
}

function normalizeHistoryMessages(messages: AgentHistoryMessage[]): ChatMessage[] {
  return messages
    .filter((message) => message.role === 'user' || message.role === 'assistant')
    .map((message) => ({
      id: message.id,
      role: message.role,
      content: message.content,
      createdAt: message.createdAt,
      status: 'done',
    }))
}

function mergeMessagesById(messages: ChatMessage[]): ChatMessage[] {
  const seen = new Set<number | string>()
  const merged: ChatMessage[] = []

  for (const message of messages) {
    if (seen.has(message.id)) continue
    seen.add(message.id)
    merged.push(message)
  }

  return merged
}

function getSuggestionTypeLabel(type: KnowledgeSuggestionType) {
  return SUGGESTION_TYPE_LABELS[type] ?? '建议'
}

function summarizeSuggestionPayload(suggestion: KnowledgeSuggestion): string {
  if (suggestion.suggestionType === 'goal_update') {
    const goal = suggestion.payload.goal
    if (goal && typeof goal === 'object' && !Array.isArray(goal)) {
      const title = (goal as { title?: unknown }).title
      if (typeof title === 'string' && title.trim()) {
        return `更新学习目标：${title.trim()}`
      }
    }
  }

  if (suggestion.suggestionType === 'plan_update') {
    const plan = suggestion.payload.plan
    const tasks = suggestion.payload.tasks
    if (plan && typeof plan === 'object' && !Array.isArray(plan)) {
      const title = (plan as { title?: unknown }).title
      const taskCount = Array.isArray(tasks) ? tasks.length : 0
      if (typeof title === 'string' && title.trim()) {
        return `新增学习计划：${title.trim()}${taskCount > 0 ? `（${taskCount} 个任务）` : ''}`
      }
    }
  }

  if (suggestion.suggestionType === 'context_update') {
    const patch = suggestion.payload.patch
    if (patch && typeof patch === 'object' && !Array.isArray(patch)) {
      const fields = Object.keys(patch)
      if (fields.length > 0) {
        return `更新学习画像：${fields.join('、')}`
      }
    }

    const edge = suggestion.payload.edge
    if (edge && typeof edge === 'object') {
      const edgeType = (edge as { type?: unknown }).type
      if (edgeType === 'has_preference') {
        return '更新学习画像：learningPreference'
      }
      if (edgeType === 'has_attribute') {
        return '更新学习画像：backgroundSummary、skillSummary'
      }
    }
  }

  const targetNode = suggestion.payload.targetNode
  if (targetNode && typeof targetNode === 'object' && 'name' in targetNode) {
    const name = (targetNode as { name?: unknown }).name
    if (typeof name === 'string' && name.trim()) {
      return name
    }
  }

  const profileNote = suggestion.payload.profileNote
  if (typeof profileNote === 'string' && profileNote.trim()) {
    return profileNote
  }

  return '这条对话结论'
}

function getSuggestionAcceptSuccessText(result: Awaited<ReturnType<typeof acceptKnowledgeSuggestion>>) {
  if (result.applied.plan) {
    const taskCount = result.applied.tasks.length
    return taskCount > 0 ? `已新增学习计划和 ${taskCount} 个任务` : '已新增学习计划'
  }
  if (result.applied.goal) {
    return '已更新学习目标'
  }
  if (result.applied.profileUpdates.length > 0) {
    return '已更新学习画像'
  }
  return '已记入 AI 教练可参考的背景'
}

export default function LearningChatPage() {
  const [conversations, setConversations] = useState<AgentConversation[]>([])
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [suggestions, setSuggestions] = useState<KnowledgeSuggestion[]>([])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [loadingSuggestions, setLoadingSuggestions] = useState(false)
  const [suggestionSubmittingId, setSuggestionSubmittingId] = useState<number | null>(null)
  const [conversationId, setConversationId] = useState<number | null>(null)
  const [loadingConversations, setLoadingConversations] = useState(false)
  const [loadingHistory, setLoadingHistory] = useState(false)
  const [loadingMoreHistory, setLoadingMoreHistory] = useState(false)
  const [historyHasMore, setHistoryHasMore] = useState(false)
  const [historyBeforeId, setHistoryBeforeId] = useState<number | null>(null)
  const [messageApi, contextHolder] = message.useMessage()

  const listEndRef = useRef<HTMLDivElement>(null)
  const shouldScrollToBottomRef = useRef(true)
  const historyRequestIdRef = useRef(0)
  // 流式过程中用 'auto' 即时滚动，避免每个 token 触发 smooth 动画互相打断造成抖动
  const streamingRef = useRef(false)
  const pendingTokensRef = useRef('')
  const flushScheduledRef = useRef(false)
  const pendingRunRef = useRef<PendingChatRun | null>(null)
  const resumeOnMountStartedRef = useRef(false)

  useEffect(() => {
    if (!shouldScrollToBottomRef.current) {
      shouldScrollToBottomRef.current = true
      return
    }

    listEndRef.current?.scrollIntoView({
      behavior: streamingRef.current ? 'auto' : 'smooth',
      block: 'end',
    })
  }, [messages])

  const conversationTitleMap = useMemo(() => {
    const map = new Map<number, string>()
    conversations.forEach((item) => map.set(item.id, item.title))
    return map
  }, [conversations])

  const latestAssistantMessageId = useMemo(() => {
    return [...messages].reverse().find((item) => item.role === 'assistant')?.id ?? null
  }, [messages])

  const visibleSuggestions = useMemo(() => {
    if (!conversationId) {
      return suggestions
    }

    return suggestions.filter((item) => (
      item.sourceConversationId === null || item.sourceConversationId === conversationId
    ))
  }, [conversationId, suggestions])

  const loadConversations = useCallback(async () => {
    setLoadingConversations(true)
    try {
      const data = await getAgentConversations()
      setConversations(data)
    } catch (error) {
      messageApi.error(error instanceof ApiError ? error.message : '加载历史对话失败')
    } finally {
      setLoadingConversations(false)
    }
  }, [messageApi])

  const loadSuggestions = useCallback(async () => {
    setLoadingSuggestions(true)
    try {
      const data = await getKnowledgeSuggestions({ status: 'pending' })
      setSuggestions(data)
    } catch (error) {
      messageApi.error(error instanceof ApiError ? error.message : '加载待确认建议失败')
    } finally {
      setLoadingSuggestions(false)
    }
  }, [messageApi])

  const loadConversationHistory = useCallback(
    async (targetConversationId: number) => {
      const requestId = historyRequestIdRef.current + 1
      historyRequestIdRef.current = requestId

      setLoadingHistory(true)
      shouldScrollToBottomRef.current = true
      setConversationId(targetConversationId)

      try {
        const response = await getAgentConversationHistory(targetConversationId, {
          limit: HISTORY_PAGE_SIZE,
        })

        if (historyRequestIdRef.current !== requestId) {
          return []
        }

        const nextMessages = normalizeHistoryMessages(response.messages ?? [])
        setMessages(nextMessages)
        setHistoryHasMore(Boolean(response.hasMore))
        setHistoryBeforeId(response.nextBeforeId ?? null)
        return nextMessages
      } catch (error) {
        if (historyRequestIdRef.current !== requestId) {
          return []
        }
        messageApi.error(error instanceof ApiError ? error.message : '加载历史消息失败')
        return []
      } finally {
        if (historyRequestIdRef.current === requestId) {
          setLoadingHistory(false)
        }
      }
    },
    [messageApi],
  )

  const handleLoadEarlierMessages = useCallback(async () => {
    if (!conversationId || !historyHasMore || !historyBeforeId || loadingMoreHistory) {
      return
    }

    setLoadingMoreHistory(true)
    shouldScrollToBottomRef.current = false

    try {
      const response = await getAgentConversationHistory(conversationId, {
        limit: HISTORY_PAGE_SIZE,
        beforeId: historyBeforeId,
      })

      const nextMessages = normalizeHistoryMessages(response.messages ?? [])
      setMessages((prev) => mergeMessagesById([...nextMessages, ...prev]))
      setHistoryHasMore(Boolean(response.hasMore))
      setHistoryBeforeId(response.nextBeforeId ?? null)
    } catch (error) {
      messageApi.error(error instanceof ApiError ? error.message : '加载更早消息失败')
    } finally {
      setLoadingMoreHistory(false)
    }
  }, [conversationId, historyBeforeId, historyHasMore, loadingMoreHistory, messageApi])

  useEffect(() => {
    void loadConversations()
    void loadSuggestions()
  }, [loadConversations, loadSuggestions])

  const handleNewConversation = useCallback(() => {
    if (sending) return

    historyRequestIdRef.current += 1
    shouldScrollToBottomRef.current = true
    setMessages([])
    setConversationId(null)
    setHistoryHasMore(false)
    setHistoryBeforeId(null)
    setInput('')
    setLoadingHistory(false)
  }, [sending])

  const updateLastAssistantMessage = useCallback((updater: (message: ChatMessage) => ChatMessage) => {
    setMessages((prev) => {
      for (let index = prev.length - 1; index >= 0; index -= 1) {
        if (prev[index]?.role !== 'assistant') continue

        const next = prev.slice()
        next[index] = updater(prev[index])
        return next
      }

      return prev
    })
  }, [])

  const appendAssistantToken = useCallback((token: string) => {
    pendingTokensRef.current += token
    if (flushScheduledRef.current) return
    flushScheduledRef.current = true

    const flush = () => {
      flushScheduledRef.current = false
      const buffered = pendingTokensRef.current
      if (!buffered) return
      pendingTokensRef.current = ''
      updateLastAssistantMessage((last) => ({
        ...last,
        content: last.content + buffered,
        status: 'streaming',
        errorMessage: undefined,
      }))
    }

    if (typeof window !== 'undefined' && typeof window.requestAnimationFrame === 'function') {
      window.requestAnimationFrame(flush)
    } else {
      setTimeout(flush, 16)
    }
  }, [updateLastAssistantMessage])

  const handleDeleteConversation = useCallback(
    async (targetConversationId: number) => {
      try {
        await deleteAgentConversation(targetConversationId)
        messageApi.success('对话已删除')

        setConversations((prev) => prev.filter((item) => item.id !== targetConversationId))

        if (conversationId === targetConversationId) {
          setConversationId(null)
          setMessages([])
          setHistoryHasMore(false)
          setHistoryBeforeId(null)
        }

        if (pendingRunRef.current?.conversationId === targetConversationId) {
          pendingRunRef.current = null
          clearPendingChatRun()
        }
      } catch (error) {
        messageApi.error(error instanceof ApiError ? error.message : '删除对话失败')
      }
    },
    [conversationId, messageApi],
  )

  const handleAcceptSuggestion = useCallback(
    async (suggestion: KnowledgeSuggestion) => {
      setSuggestionSubmittingId(suggestion.id)
      try {
        const result = await acceptKnowledgeSuggestion(suggestion.id)
        messageApi.success(getSuggestionAcceptSuccessText(result))
        await loadSuggestions()
      } catch (error) {
        messageApi.error(error instanceof ApiError ? error.message : '确认建议失败')
      } finally {
        setSuggestionSubmittingId(null)
      }
    },
    [loadSuggestions, messageApi],
  )

  const handleRejectSuggestion = useCallback(
    async (suggestion: KnowledgeSuggestion) => {
      setSuggestionSubmittingId(suggestion.id)
      try {
        await rejectKnowledgeSuggestion(suggestion.id)
        messageApi.success('已忽略该建议')
        await loadSuggestions()
      } catch (error) {
        messageApi.error(error instanceof ApiError ? error.message : '忽略建议失败')
      } finally {
        setSuggestionSubmittingId(null)
      }
    },
    [loadSuggestions, messageApi],
  )

  const handleRetryLastMessage = useCallback((failedAssistantMessageId: number | string) => {
    if (sending) {
      return
    }

    const failedAssistantIndex = messages.findIndex(
      (item) => item.id === failedAssistantMessageId && item.role === 'assistant' && item.status === 'error',
    )
    if (failedAssistantIndex < 0) {
      return
    }

    let previousUserIndex = -1
    for (let index = failedAssistantIndex - 1; index >= 0; index -= 1) {
      if (messages[index]?.role === 'user') {
        previousUserIndex = index
        break
      }
    }

    const previousUserMessage = messages[previousUserIndex]
    if (!previousUserMessage?.content) {
      return
    }

    pendingTokensRef.current = ''
    shouldScrollToBottomRef.current = true
    setMessages((prev) => prev.filter((_, index) => index !== previousUserIndex && index !== failedAssistantIndex))
    setInput(previousUserMessage.content)
    messageApi.info('已回退上一条消息，可重新发送')
  }, [messageApi, messages, sending])

  const rememberStreamProgress = useCallback((data: ChatStreamEvent) => {
    if (typeof data.run_id !== 'string' || !data.run_id || typeof data.seq !== 'number') {
      return
    }

    if (data.type === 'run_started' && typeof data.conversation_id === 'number') {
      const nextRun = {
        runId: data.run_id,
        conversationId: data.conversation_id,
        lastSeq: data.seq,
      }
      pendingRunRef.current = nextRun
      writePendingChatRun(nextRun)
      setConversationId(data.conversation_id)
      return
    }

    const current = pendingRunRef.current
    if (!current || current.runId !== data.run_id) {
      return
    }

    const nextRun = {
      ...current,
      lastSeq: Math.max(current.lastSeq, data.seq),
    }
    pendingRunRef.current = nextRun
    writePendingChatRun(nextRun)
  }, [])

  const consumeAgentStream = useCallback(async (response: Response) => {
    let nextConversationId = conversationId
    let completed = false

    await readSseStream(response, async (data) => {
      rememberStreamProgress(data)

      if (data.type === 'run_started' && typeof data.conversation_id === 'number') {
        nextConversationId = data.conversation_id
        setConversationId(data.conversation_id)
        return
      }

      if (data.type === 'token' && typeof data.content === 'string') {
        appendAssistantToken(data.content)
        return
      }

      if (data.type === 'tool_call' || data.type === 'tool_result') {
        // Tool events remain hidden in the UI; they are consumed to keep the SSE stream healthy.
        if (
          data.type === 'tool_result'
          && (data.name === 'propose_context_suggestion' || data.name === 'fallback_context_suggestions')
        ) {
          const toolError = extractSuggestionToolError(data.result)
          if (toolError) {
            messageApi.warning(`待确认卡片创建失败：${toolError}`)
          }
        }
        return
      }

      if (data.type === 'done' && typeof data.conversation_id === 'number') {
        completed = true
        nextConversationId = data.conversation_id
        pendingRunRef.current = null
        clearPendingChatRun()
        setConversationId(data.conversation_id)
        updateLastAssistantMessage((last) => ({
          ...last,
          status: 'done',
          errorMessage: undefined,
        }))
        return
      }

      if (data.type === 'error') {
        pendingRunRef.current = null
        clearPendingChatRun()
        throw new Error(typeof data.content === 'string' ? data.content : 'Agent 运行失败')
      }
    })

    if (!completed) {
      throw new Error('对话流中断')
    }

    return { nextConversationId, completed }
  }, [appendAssistantToken, conversationId, messageApi, rememberStreamProgress, updateLastAssistantMessage])

  const resumePendingRun = useCallback(async (
    run: PendingChatRun,
    options: { afterSeq?: number; resetAssistant?: boolean } = {},
  ) => {
    const token = getAuthToken()
    if (!token) {
      throw new Error('未登录，请先登录后再使用 AI 教练')
    }

    if (options.resetAssistant) {
      pendingTokensRef.current = ''
      updateLastAssistantMessage((last) => ({
        ...last,
        content: '',
        status: 'streaming',
        errorMessage: undefined,
      }))
    }

    const afterSeq = options.afterSeq ?? run.lastSeq
    const response = await fetch(
      `${AGENT_BASE}/api/chat/runs/${encodeURIComponent(run.runId)}/events?after_seq=${afterSeq}`,
      {
        method: 'GET',
        headers: {
          Authorization: `Bearer ${token}`,
          'Last-Event-ID': `${run.runId}:${afterSeq}`,
        },
      },
    )

    return consumeAgentStream(response)
  }, [consumeAgentStream, updateLastAssistantMessage])

  useEffect(() => {
    if (resumeOnMountStartedRef.current) {
      return
    }

    const pending = readPendingChatRun()
    if (!pending) {
      return
    }

    resumeOnMountStartedRef.current = true
    pendingRunRef.current = pending
    let cancelled = false

    const run = async () => {
      const token = getAuthToken()
      if (!token) {
        pendingRunRef.current = null
        clearPendingChatRun()
        return
      }

      setSending(true)
      streamingRef.current = true
      shouldScrollToBottomRef.current = true

      try {
        const loadedMessages = await loadConversationHistory(pending.conversationId)
        if (cancelled) return

        const lastLoadedMessage = loadedMessages[loadedMessages.length - 1]
        if (lastLoadedMessage?.role === 'assistant') {
          pendingRunRef.current = null
          clearPendingChatRun()
          return
        }

        setMessages((prev) => [
          ...prev,
          {
            id: `resume-assistant-${pending.runId}`,
            role: 'assistant',
            content: '',
            status: 'streaming',
          },
        ])

        const result = await resumePendingRun(pending, { afterSeq: 0, resetAssistant: true })
        if (result.completed) {
          await loadConversationHistory(result.nextConversationId ?? pending.conversationId)
        }
        await loadConversations()
        await loadSuggestions()
      } catch (error) {
        const errorMessage = error instanceof Error ? error.message : '恢复对话流失败'
        updateLastAssistantMessage((last) => ({
          ...last,
          status: 'error',
          errorMessage,
        }))
        messageApi.error(errorMessage)
      } finally {
        streamingRef.current = false
        setSending(false)
      }
    }

    void run()

    return () => {
      cancelled = true
    }
  }, [
    loadConversationHistory,
    loadConversations,
    loadSuggestions,
    messageApi,
    resumePendingRun,
    updateLastAssistantMessage,
  ])

  const handleSend = useCallback(async () => {
    const text = input.trim()
    if (!text || sending) return

    const token = getAuthToken()
    if (!token) {
      messageApi.error('未登录，请先登录后再使用 AI 教练')
      return
    }

    const wasNewConversation = conversationId === null

    shouldScrollToBottomRef.current = true
    setMessages((prev) => [
      ...prev,
      {
        id: `user-${Date.now()}`,
        role: 'user',
        content: text,
        status: 'done',
      },
      {
        id: `assistant-${Date.now()}`,
        role: 'assistant',
        content: '',
        status: 'sending',
      },
    ])
    setInput('')
    setSending(true)
    streamingRef.current = true
    pendingTokensRef.current = ''

    try {
      const response = await fetch(`${AGENT_BASE}/api/chat`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          message: text,
          conversation_id: conversationId,
        }),
      })

      const result = await consumeAgentStream(response)
      const nextConversationId = result.nextConversationId

      if (wasNewConversation && nextConversationId) {
        await loadConversations()
      } else if (nextConversationId) {
        await loadConversations()
      }
      await loadSuggestions()
    } catch (error) {
      let finalError = error
      const pendingRun = pendingRunRef.current
      if (pendingRun) {
        try {
          await resumePendingRun(pendingRun, { afterSeq: pendingRun.lastSeq })
          await loadConversations()
          await loadSuggestions()
          finalError = null
        } catch (resumeError) {
          finalError = resumeError
        }
      }

      if (finalError === null) {
        return
      }

      const errorMessage = finalError instanceof Error ? finalError.message : '发送失败'
      updateLastAssistantMessage((last) => ({
        ...last,
        status: 'error',
        errorMessage,
      }))
      messageApi.error(errorMessage)
    } finally {
      streamingRef.current = false
      if (pendingTokensRef.current) {
        const remaining = pendingTokensRef.current
        pendingTokensRef.current = ''
        updateLastAssistantMessage((last) => ({
          ...last,
          content: last.content + remaining,
        }))
      }
      setSending(false)
    }
  }, [
    consumeAgentStream,
    conversationId,
    input,
    loadConversations,
    loadSuggestions,
    messageApi,
    resumePendingRun,
    sending,
    updateLastAssistantMessage,
  ])

  const handleKeyDown = useCallback((event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      void handleSend()
    }
  }, [handleSend])

  const renderSuggestionPanel = useCallback((panelSuggestions: KnowledgeSuggestion[]) => {
    if (panelSuggestions.length === 0) return null

    return (
      <div
        style={{
          width: '100%',
          border: '1px solid #e6f4ff',
          borderRadius: 8,
          padding: 12,
          background: '#fbfdff',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, marginBottom: 10 }}>
          <Typography.Text strong>这条回复有内容待你确认</Typography.Text>
          <Button size="small" onClick={() => void loadSuggestions()} loading={loadingSuggestions}>
            刷新
          </Button>
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {panelSuggestions.map((suggestion) => {
            const submitting = suggestionSubmittingId === suggestion.id

            return (
              <div
                key={suggestion.id}
                style={{
                  border: '1px solid #f0f0f0',
                  borderRadius: 8,
                  padding: 12,
                  background: '#fff',
                }}
              >
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 8 }}>
                  <Tag color={SUGGESTION_TYPE_COLORS[suggestion.suggestionType]}>
                    {getSuggestionTypeLabel(suggestion.suggestionType)}
                  </Tag>
                  <Typography.Text strong style={{ flex: 1 }}>
                    {suggestion.title}
                  </Typography.Text>
                </div>
                {suggestion.description ? (
                  <Typography.Paragraph type="secondary" style={{ marginBottom: 8 }}>
                    {suggestion.description}
                  </Typography.Paragraph>
                ) : null}
                <Typography.Paragraph style={{ marginBottom: 8 }}>
                  AI 想记下：{summarizeSuggestionPayload(suggestion)}
                </Typography.Paragraph>
                {suggestion.reason ? (
                  <Typography.Paragraph type="secondary" style={{ marginBottom: 12 }}>
                    依据：{suggestion.reason}
                  </Typography.Paragraph>
                ) : null}
                {suggestion.suggestionType === 'context_update' ? (
                  <Alert
                    type="info"
                    showIcon
                    message="将只更新学习画像"
                    description="确认后仅写入目标角色、背景、技能、弱点、学习偏好或简历快照这些白名单字段。"
                    style={{ marginBottom: 12 }}
                  />
                ) : null}
                {suggestion.suggestionType === 'goal_update' ? (
                  <Alert
                    type="info"
                    showIcon
                    message="将写入学习目标"
                    description="确认后会新增或更新学习目标，不会写入学习画像偏好字段。"
                    style={{ marginBottom: 12 }}
                  />
                ) : null}
                {suggestion.suggestionType === 'plan_update' ? (
                  <Alert
                    type="info"
                    showIcon
                    message="将新增学习计划"
                    description="确认后会创建学习计划和关联任务，不会把短期安排写入学习画像。"
                    style={{ marginBottom: 12 }}
                  />
                ) : null}
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <Button
                    type="primary"
                    size="small"
                    loading={submitting}
                    onClick={() => void handleAcceptSuggestion(suggestion)}
                  >
                    确认记下
                  </Button>
                  <Button
                    size="small"
                    loading={submitting}
                    onClick={() => void handleRejectSuggestion(suggestion)}
                  >
                    忽略
                  </Button>
                </div>
              </div>
            )
          })}
        </div>
      </div>
    )
  }, [
    handleAcceptSuggestion,
    handleRejectSuggestion,
    loadSuggestions,
    loadingSuggestions,
    suggestionSubmittingId,
  ])

  const renderMessage = useCallback((item: ChatMessage) => {
    if (item.role === 'tool' || item.role === 'system') {
      return null
    }

    const isUser = item.role === 'user'
    const assistantStatusText =
      item.status === 'sending'
        ? '发送中...'
        : item.status === 'streaming'
          ? '生成中...'
          : item.status === 'error'
            ? item.errorMessage || '发送失败'
            : ''

    return (
      <div
        key={item.id}
        style={{
          display: 'flex',
          flexDirection: isUser ? 'row-reverse' : 'row',
          alignItems: 'flex-start',
          gap: 8,
          marginBottom: 12,
        }}
      >
        <Avatar
          icon={isUser ? <UserOutlined /> : <RobotOutlined />}
          style={{
            backgroundColor: isUser ? '#564B60' : '#888',
            flexShrink: 0,
          }}
        />
        <div
          style={{
            maxWidth: '70%',
            display: 'flex',
            flexDirection: 'column',
            alignItems: isUser ? 'flex-end' : 'flex-start',
            gap: 8,
          }}
        >
          <div
            style={{
              width: '100%',
              background: '#f0f0f0',
              color: '#333',
              padding: '8px 12px',
              borderRadius: 8,
              whiteSpace: isUser ? 'pre-wrap' : 'normal',
              wordBreak: 'break-word',
              overflowWrap: 'anywhere',
            }}
          >
            {isUser ? (
              item.content
            ) : item.content ? (
              <div className="chat-markdown">
                <ReactMarkdown remarkPlugins={[remarkGfm]}>
                  {normalizeInlineTable(item.content)}
                </ReactMarkdown>
              </div>
            ) : assistantStatusText ? (
              <Typography.Text type={item.status === 'error' ? 'danger' : 'secondary'}>
                {assistantStatusText}
              </Typography.Text>
            ) : (
              ' '
            )}

            {!isUser && item.status === 'error' ? (
              <div style={{ marginTop: 8 }}>
                <Button size="small" onClick={() => handleRetryLastMessage(item.id)} disabled={sending}>
                  重试上一条消息
                </Button>
              </div>
            ) : null}
          </div>

          {!isUser && item.id === latestAssistantMessageId
            ? renderSuggestionPanel(visibleSuggestions)
            : null}
        </div>
      </div>
    )
  }, [
    handleRetryLastMessage,
    latestAssistantMessageId,
    renderSuggestionPanel,
    sending,
    visibleSuggestions,
  ])

  return (
    <Layout
      style={{
        height: '100%',
        minHeight: 0,
        background: '#fff',
        borderRadius: 8,
        overflow: 'hidden',
      }}
    >
      {contextHolder}
      <Sider width={280} style={siderStyle}>
        <div style={{ fontSize: 16, fontWeight: 600, marginBottom: 16 }}>AI 教练</div>
        <Button block icon={<PlusOutlined />} onClick={handleNewConversation} disabled={sending}>
          新建对话
        </Button>

        <div style={{ marginTop: 16, flex: 1, minHeight: 0, overflowY: 'auto' }}>
          {loadingConversations ? (
            <div style={{ paddingTop: 8 }}>
              <Skeleton active paragraph={{ rows: 6 }} title={false} />
            </div>
          ) : conversations.length === 0 ? (
            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无历史对话" style={{ marginTop: 32 }} />
          ) : (
            conversations.map((item) => {
              const selected = item.id === conversationId

              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => void loadConversationHistory(item.id)}
                  disabled={sending || loadingHistory}
                  style={{
                    width: '100%',
                    textAlign: 'left',
                    border: selected ? '1px solid #564B60' : '1px solid #f0f0f0',
                    background: selected ? '#f7f3fb' : '#fff',
                    borderRadius: 8,
                    padding: 12,
                    marginBottom: 8,
                    cursor: sending ? 'not-allowed' : 'pointer',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'flex-start', gap: 8 }}>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div
                        style={{
                          fontSize: 14,
                          fontWeight: 500,
                          color: '#222',
                          display: '-webkit-box',
                          WebkitLineClamp: 2,
                          WebkitBoxOrient: 'vertical',
                          overflow: 'hidden',
                        }}
                      >
                        {item.title || `对话 #${item.id}`}
                      </div>
                      <div style={{ fontSize: 12, color: '#999', marginTop: 6 }}>
                        {formatConversationTime(item.updatedAt)}
                      </div>
                    </div>
                    <Popconfirm
                      title="确认删除该对话吗？"
                      okText="删除"
                      cancelText="取消"
                      onConfirm={(event) => {
                        event?.stopPropagation()
                        return handleDeleteConversation(item.id)
                      }}
                      onPopupClick={(event) => event.stopPropagation()}
                    >
                      <Button
                        type="text"
                        size="small"
                        icon={<DeleteOutlined />}
                        danger
                        onClick={(event) => event.stopPropagation()}
                      />
                    </Popconfirm>
                  </div>
                </button>
              )
            })
          )}
        </div>
      </Sider>
      <Content style={{ display: 'flex', flexDirection: 'column', padding: 16, minHeight: 0 }}>
        <div style={{ flex: 1, overflowY: 'auto', paddingRight: 8 }}>
          {loadingHistory ? (
            <div style={{ display: 'flex', justifyContent: 'center', paddingTop: 80 }}>
              <Spin />
            </div>
          ) : (
            <>
              {historyHasMore ? (
                <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 16 }}>
                  <Button onClick={() => void handleLoadEarlierMessages()} loading={loadingMoreHistory}>
                    加载更早消息
                  </Button>
                </div>
              ) : null}

              {messages.length === 0 ? (
                <div style={{ textAlign: 'center', color: '#999', marginTop: 80 }}>
                  <MessageOutlined style={{ fontSize: 24, marginBottom: 12 }} />
                  <div>
                    {conversationId
                      ? `当前对话：${conversationTitleMap.get(conversationId) ?? `#${conversationId}`}`
                      : '开始与 AI 教练对话吧'}
                  </div>
                </div>
              ) : (
                messages.map(renderMessage)
              )}
            </>
          )}
          <div ref={listEndRef} />
        </div>
        <div style={{ display: 'flex', gap: 8, marginTop: 12 }}>
          <Input.TextArea
            value={input}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="请输入消息，Enter 发送，Shift+Enter 换行"
            autoSize={{ minRows: 2, maxRows: 6 }}
            disabled={sending || loadingHistory}
            style={{ flex: 1 }}
          />
          <Button
            type="primary"
            onClick={() => void handleSend()}
            loading={sending}
            disabled={!input.trim() || loadingHistory}
            style={{ alignSelf: 'flex-end' }}
          >
            发送
          </Button>
        </div>
        <Typography.Text type="secondary" style={{ marginTop: 8, fontSize: 12 }}>
          assistant 回复支持 Markdown 渲染；新对话首次发送成功后会自动出现在左侧历史列表。
        </Typography.Text>
      </Content>
    </Layout>
  )
}
