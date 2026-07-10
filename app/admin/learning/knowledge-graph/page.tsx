'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Col,
  Collapse,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tabs,
  Tag,
  Typography,
  message,
} from 'antd'
import type { ColumnsType } from 'antd/es/table'

import {
  acceptKnowledgeSuggestion,
  createKnowledgeEdge,
  createKnowledgeNode,
  deleteKnowledgeEdge,
  deleteKnowledgeNode,
  getKnowledgeEdges,
  getKnowledgeGoalGraph,
  getKnowledgeGoalNextPath,
  getKnowledgeNodes,
  getKnowledgeSuggestions,
  getKnowledgeSummary,
  getLearningGoals,
  initializeKnowledgeGraph,
  rejectKnowledgeSuggestion,
  updateKnowledgeEdge,
  updateKnowledgeNode,
  type KnowledgeEdge,
  type KnowledgeEdgePayload,
  type KnowledgeEdgeType,
  type KnowledgeGoalGraph,
  type KnowledgeGoalNextPath,
  type KnowledgeInitializeResult,
  type KnowledgeInitializePayload,
  type KnowledgeMasteryLevel,
  type KnowledgeNode,
  type KnowledgeNodePayload,
  type KnowledgeNodeStatus,
  type KnowledgeNodeType,
  type KnowledgeSuggestion,
  type KnowledgeSuggestionType,
  type KnowledgeSummary,
  type LearningGoal,
} from '@/lib/api/private'
import { ApiError } from '@/lib/api/client'

const NODE_TYPE_LABELS: Record<KnowledgeNodeType, string> = {
  skill: '技能背景',
  concept: '知识点',
  project: '项目证据',
  goal: '学习目标',
  weakness: '卡点',
  resource: '学习资料',
}

const NODE_TYPE_COLORS: Record<KnowledgeNodeType, string> = {
  skill: 'blue',
  concept: 'cyan',
  project: 'purple',
  goal: 'green',
  weakness: 'orange',
  resource: 'geekblue',
}

const MASTERY_LABELS: Record<KnowledgeMasteryLevel, string> = {
  unknown: '未知',
  learning: '学习中',
  familiar: '熟悉',
  proficient: '熟练',
}

const EDGE_TYPE_LABELS: Record<KnowledgeEdgeType, string> = {
  depends_on: '前置依赖',
  contains: '包含',
  supports_goal: '支撑目标',
  used_in_project: '项目使用',
  has_weakness: '关联卡点',
  recommended_resource: '推荐资料',
  next_step: '下一步建议',
  proves: '项目证明',
}

const NODE_TYPE_OPTIONS: Array<{ label: string; value: KnowledgeNodeType }> = [
  { label: NODE_TYPE_LABELS.skill, value: 'skill' },
  { label: NODE_TYPE_LABELS.concept, value: 'concept' },
  { label: NODE_TYPE_LABELS.project, value: 'project' },
  { label: NODE_TYPE_LABELS.goal, value: 'goal' },
  { label: NODE_TYPE_LABELS.weakness, value: 'weakness' },
  { label: NODE_TYPE_LABELS.resource, value: 'resource' },
]

const NODE_STATUS_OPTIONS: Array<{ label: string; value: KnowledgeNodeStatus }> = [
  { label: '启用', value: 'active' },
  { label: '归档', value: 'archived' },
]

const MASTERY_OPTIONS: Array<{ label: string; value: KnowledgeMasteryLevel }> = [
  { label: MASTERY_LABELS.unknown, value: 'unknown' },
  { label: MASTERY_LABELS.learning, value: 'learning' },
  { label: MASTERY_LABELS.familiar, value: 'familiar' },
  { label: MASTERY_LABELS.proficient, value: 'proficient' },
]

const EDGE_TYPE_OPTIONS: Array<{ label: string; value: KnowledgeEdgeType }> = [
  { label: EDGE_TYPE_LABELS.depends_on, value: 'depends_on' },
  { label: EDGE_TYPE_LABELS.contains, value: 'contains' },
  { label: EDGE_TYPE_LABELS.supports_goal, value: 'supports_goal' },
  { label: EDGE_TYPE_LABELS.used_in_project, value: 'used_in_project' },
  { label: EDGE_TYPE_LABELS.has_weakness, value: 'has_weakness' },
  { label: EDGE_TYPE_LABELS.recommended_resource, value: 'recommended_resource' },
  { label: EDGE_TYPE_LABELS.next_step, value: 'next_step' },
  { label: EDGE_TYPE_LABELS.proves, value: 'proves' },
]

const SUGGESTION_TYPE_LABELS: Record<KnowledgeSuggestionType, string> = {
  weakness: '卡点建议',
  resource: '资料建议',
  context_update: '更新学习画像',
  edge: '关联建议',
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

type NodeFormValues = {
  nodeType: KnowledgeNodeType
  name: string
  slug: string
  description?: string
  status: KnowledgeNodeStatus
  masteryLevel: KnowledgeMasteryLevel
  importance: number
  metadata?: string
}

type EdgeFormValues = {
  sourceNodeId: number
  targetNodeId: number
  edgeType: KnowledgeEdgeType
  weight: number
  description?: string
  metadata?: string
}

type InitializeFormValues = {
  sources: Array<'goals' | 'plans' | 'skills' | 'projects'>
  overwriteAuto: boolean
}

function getErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message
  }
  if (error instanceof Error) {
    return error.message
  }
  return '操作失败，请稍后重试'
}

function parseMetadata(value?: string): Record<string, unknown> | undefined {
  const trimmed = value?.trim()
  if (!trimmed) return undefined
  return JSON.parse(trimmed) as Record<string, unknown>
}

function stringifyMetadata(value?: Record<string, unknown>) {
  if (!value || Object.keys(value).length === 0) return ''
  return JSON.stringify(value, null, 2)
}

function getMetadataText(
  metadata: Record<string, unknown> | undefined,
  key: string,
): string | null {
  const value = metadata?.[key]
  return typeof value === 'string' && value.trim() ? value : null
}

function getNodeLabel(type: KnowledgeNodeType): string {
  return NODE_TYPE_LABELS[type] ?? type
}

function getEdgeLabel(type: KnowledgeEdgeType): string {
  return EDGE_TYPE_LABELS[type] ?? type
}

function getMasteryLabel(level: KnowledgeMasteryLevel): string {
  return MASTERY_LABELS[level] ?? level
}

function getSuggestionTypeLabel(type: KnowledgeSuggestionType): string {
  return SUGGESTION_TYPE_LABELS[type] ?? type
}

function translateMissingSignal(signal: string): string {
  const normalized = signal.toLowerCase()

  if (normalized.includes('recommended_resource')) {
    return 'AI 还不知道这个目标适合参考哪些资料，所以无法给出有依据的资料推荐。'
  }

  if (normalized.includes('has_weakness')) {
    return 'AI 还不知道你在这个目标上具体卡在哪里，所以只能给出比较泛的下一步建议。'
  }

  if (normalized.includes('next_step')) {
    return 'AI 还没有明确的下一步学习顺序，建议补充一个优先要学的知识点。'
  }

  if (normalized.includes('supports_goal')) {
    return 'AI 还不知道哪些技能或项目可以支撑这个目标，建议先补充目标关联背景。'
  }

  return signal
}

function translatePreviewError(error: string): string {
  if (error.includes('目标尚未关联图谱节点')) {
    return 'AI 还没有把这个目标和可读取的学习背景关联起来。请先同步一次现有学习数据。'
  }

  if (error.includes('目标不存在')) {
    return '这个学习目标已经不存在或不可访问。请回到学习目标列表确认。'
  }

  return '暂时无法读取这个目标的 AI 可参考背景，请稍后重试。'
}

function getNodeDisplayText(node: KnowledgeNode): string {
  return node.description ||
    getMetadataText(node.metadata, 'sourceTitle') ||
    getMetadataText(node.metadata, 'source') ||
    '暂无补充说明'
}

function buildInitializePayload(
  sources: InitializeFormValues['sources'],
  overwriteAuto: boolean,
): KnowledgeInitializePayload {
  return {
    sources,
    overwriteAuto,
  }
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

  const sourceNodeId = suggestion.payload.sourceNodeId
  const targetNodeId = suggestion.payload.targetNodeId
  if (typeof sourceNodeId === 'number' && typeof targetNodeId === 'number') {
    return `关联 #${sourceNodeId} 与 #${targetNodeId}`
  }

  return '等待你确认后才会写入 AI 可参考的背景'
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
  return '已写入 AI 可参考的背景'
}

export default function KnowledgeGraphPage() {
  const [messageApi, contextHolder] = message.useMessage()
  const [nodeForm] = Form.useForm<NodeFormValues>()
  const [edgeForm] = Form.useForm<EdgeFormValues>()
  const [initializeForm] = Form.useForm<InitializeFormValues>()

  const [summary, setSummary] = useState<KnowledgeSummary | null>(null)
  const [nodes, setNodes] = useState<KnowledgeNode[]>([])
  const [edges, setEdges] = useState<KnowledgeEdge[]>([])
  const [goals, setGoals] = useState<LearningGoal[]>([])
  const [suggestions, setSuggestions] = useState<KnowledgeSuggestion[]>([])
  const [selectedGoalId, setSelectedGoalId] = useState<number | null>(null)
  const [goalGraph, setGoalGraph] = useState<KnowledgeGoalGraph | null>(null)
  const [goalNextPath, setGoalNextPath] = useState<KnowledgeGoalNextPath | null>(null)
  const [previewError, setPreviewError] = useState<string | null>(null)
  const [initializeResult, setInitializeResult] = useState<KnowledgeInitializeResult | null>(null)
  const [loading, setLoading] = useState(false)
  const [previewLoading, setPreviewLoading] = useState(false)
  const [nodeModalOpen, setNodeModalOpen] = useState(false)
  const [edgeModalOpen, setEdgeModalOpen] = useState(false)
  const [nodeSubmitting, setNodeSubmitting] = useState(false)
  const [edgeSubmitting, setEdgeSubmitting] = useState(false)
  const [initializeSubmitting, setInitializeSubmitting] = useState(false)
  const [suggestionSubmittingId, setSuggestionSubmittingId] = useState<number | null>(null)
  const [editingNode, setEditingNode] = useState<KnowledgeNode | null>(null)
  const [editingEdge, setEditingEdge] = useState<KnowledgeEdge | null>(null)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  const loadData = useCallback(async () => {
    setLoading(true)
    setErrorMessage(null)
    try {
      const [summaryData, nodesData, edgesData, goalsData, suggestionData] = await Promise.all([
        getKnowledgeSummary(),
        getKnowledgeNodes(),
        getKnowledgeEdges(),
        getLearningGoals(),
        getKnowledgeSuggestions({ status: 'pending' }),
      ])
      setSummary(summaryData)
      setNodes(nodesData)
      setEdges(edgesData)
      setGoals(goalsData)
      setSuggestions(suggestionData)
      if (!selectedGoalId && goalsData.length > 0) {
        setSelectedGoalId(goalsData[0].id)
      }
    } catch (error) {
      const messageText = getErrorMessage(error)
      setErrorMessage(messageText)
      messageApi.error(messageText)
    } finally {
      setLoading(false)
    }
  }, [messageApi, selectedGoalId])

  useEffect(() => {
    void loadData()
  }, [loadData])

  const loadPreview = useCallback(async (goalId: number) => {
    setPreviewLoading(true)
    setPreviewError(null)
    try {
      const [graphData, nextPathData] = await Promise.all([
        getKnowledgeGoalGraph(goalId),
        getKnowledgeGoalNextPath(goalId),
      ])
      setGoalGraph(graphData)
      setGoalNextPath(nextPathData)
    } catch (error) {
      const messageText = getErrorMessage(error)
      setPreviewError(messageText)
      messageApi.error(messageText)
      setGoalGraph(null)
      setGoalNextPath(null)
    } finally {
      setPreviewLoading(false)
    }
  }, [messageApi])

  useEffect(() => {
    if (!selectedGoalId) return
    void loadPreview(selectedGoalId)
  }, [loadPreview, selectedGoalId])

  const nodeNameMap = useMemo(() => {
    const map = new Map<number, string>()
    nodes.forEach((node) => map.set(node.id, node.name))
    return map
  }, [nodes])

  const selectedGoal = useMemo(
    () => goals.find((goal) => goal.id === selectedGoalId) ?? null,
    [goals, selectedGoalId],
  )

  const goalContextNodes = useMemo(() => {
    const groups: Record<KnowledgeNodeType, KnowledgeNode[]> = {
      skill: [],
      concept: [],
      project: [],
      goal: [],
      weakness: [],
      resource: [],
    }

    goalGraph?.nodes.forEach((node) => {
      groups[node.nodeType].push(node)
    })

    return groups
  }, [goalGraph])

  const readableMissingSignals = useMemo(
    () => goalGraph?.missingSignals.map(translateMissingSignal) ?? [],
    [goalGraph],
  )

  const nodeTypeCounts = useMemo(() => {
    const counts: Record<KnowledgeNodeType, number> = {
      skill: 0,
      concept: 0,
      project: 0,
      goal: 0,
      weakness: 0,
      resource: 0,
    }

    nodes.forEach((node) => {
      counts[node.nodeType] += 1
    })

    return counts
  }, [nodes])

  const coachReadyItems = useMemo(() => {
    const currentGoalTitle = selectedGoal?.title ?? '尚未选择目标'

    return [
      {
        label: '学习目标',
        value: summary?.goalCount ?? nodeTypeCounts.goal,
        description: currentGoalTitle,
      },
      {
        label: '技能背景',
        value: summary?.coverage.skillsLinked ?? nodeTypeCounts.skill,
        description: '来自技能列表和手工补充',
      },
      {
        label: '项目证据',
        value: summary?.coverage.projectsLinked ?? nodeTypeCounts.project,
        description: '用于判断能力是否有作品支撑',
      },
      {
        label: '卡点与资料',
        value: (summary?.weaknessCount ?? nodeTypeCounts.weakness) + (summary?.resourceCount ?? nodeTypeCounts.resource),
        description: '决定建议能否具体到下一步',
      },
    ]
  }, [nodeTypeCounts, selectedGoal, summary])

  const contextUseCases = useMemo(
    () => [
      '生成学习计划时，优先读取目标关联的技能、项目、卡点和资料。',
      '回答“我下一步学什么”时，先看当前目标缺哪些上下文，再给建议。',
      '如果资料或卡点缺失，AI 会说明依据不足，而不是编造推荐理由。',
    ],
    [],
  )

  const refreshAll = useCallback(async () => {
    await loadData()
    if (selectedGoalId) {
      await loadPreview(selectedGoalId)
    }
  }, [loadData, loadPreview, selectedGoalId])

  const openCreateNodeModal = () => {
    setEditingNode(null)
    setNodeModalOpen(true)
  }

  const openEditNodeModal = (record: KnowledgeNode) => {
    setEditingNode(record)
    setNodeModalOpen(true)
  }

  const openCreateEdgeModal = () => {
    setEditingEdge(null)
    setEdgeModalOpen(true)
  }

  const openEditEdgeModal = (record: KnowledgeEdge) => {
    setEditingEdge(record)
    setEdgeModalOpen(true)
  }

  const handleNodeModalOpenChange = (open: boolean) => {
    if (!open) return
    if (!editingNode) {
      nodeForm.setFieldsValue({
        nodeType: 'skill',
        name: '',
        slug: '',
        description: '',
        status: 'active',
        masteryLevel: 'unknown',
        importance: 50,
        metadata: '',
      })
      return
    }
    nodeForm.setFieldsValue({
      nodeType: editingNode.nodeType,
      name: editingNode.name,
      slug: editingNode.slug,
      description: editingNode.description ?? '',
      status: editingNode.status,
      masteryLevel: editingNode.masteryLevel,
      importance: editingNode.importance,
      metadata: stringifyMetadata(editingNode.metadata),
    })
  }

  const handleEdgeModalOpenChange = (open: boolean) => {
    if (!open) return
    if (!editingEdge) {
      edgeForm.setFieldsValue({
        sourceNodeId: undefined,
        targetNodeId: undefined,
        edgeType: 'supports_goal',
        weight: 50,
        description: '',
        metadata: '',
      })
      return
    }
    edgeForm.setFieldsValue({
      sourceNodeId: editingEdge.sourceNodeId,
      targetNodeId: editingEdge.targetNodeId,
      edgeType: editingEdge.edgeType,
      weight: editingEdge.weight,
      description: editingEdge.description ?? '',
      metadata: stringifyMetadata(editingEdge.metadata),
    })
  }

  const closeNodeModal = () => {
    if (nodeSubmitting) return
    setNodeModalOpen(false)
    setEditingNode(null)
    nodeForm.resetFields()
  }

  const closeEdgeModal = () => {
    if (edgeSubmitting) return
    setEdgeModalOpen(false)
    setEditingEdge(null)
    edgeForm.resetFields()
  }

  const handleNodeSubmit = async () => {
    const values = await nodeForm.validateFields()
    let metadata: Record<string, unknown> | undefined
    try {
      metadata = parseMetadata(values.metadata)
    } catch {
      messageApi.error('附加数据必须是合法 JSON')
      return
    }

    const payload: KnowledgeNodePayload = {
      nodeType: values.nodeType,
      name: values.name.trim(),
      slug: values.slug.trim(),
      description: values.description?.trim() || null,
      status: values.status,
      masteryLevel: values.masteryLevel,
      importance: values.importance,
      metadata,
    }

    setNodeSubmitting(true)
    try {
      if (editingNode) {
        await updateKnowledgeNode(editingNode.id, payload)
        messageApi.success('背景已更新')
      } else {
        await createKnowledgeNode(payload)
        messageApi.success('背景已创建')
      }
      closeNodeModal()
      await refreshAll()
    } catch (error) {
      messageApi.error(getErrorMessage(error))
    } finally {
      setNodeSubmitting(false)
    }
  }

  const handleEdgeSubmit = async () => {
    const values = await edgeForm.validateFields()
    let metadata: Record<string, unknown> | undefined
    try {
      metadata = parseMetadata(values.metadata)
    } catch {
      messageApi.error('附加数据必须是合法 JSON')
      return
    }

    const payload: KnowledgeEdgePayload = {
      sourceNodeId: values.sourceNodeId,
      targetNodeId: values.targetNodeId,
      edgeType: values.edgeType,
      weight: values.weight,
      description: values.description?.trim() || null,
      metadata,
    }

    setEdgeSubmitting(true)
    try {
      if (editingEdge) {
        await updateKnowledgeEdge(editingEdge.id, payload)
        messageApi.success('关联已更新')
      } else {
        await createKnowledgeEdge(payload)
        messageApi.success('关联已创建')
      }
      closeEdgeModal()
      await refreshAll()
    } catch (error) {
      messageApi.error(getErrorMessage(error))
    } finally {
      setEdgeSubmitting(false)
    }
  }

  const handleDeleteNode = async (record: KnowledgeNode) => {
    try {
      await deleteKnowledgeNode(record.id)
      messageApi.success('背景已删除')
      await refreshAll()
    } catch (error) {
      messageApi.error(getErrorMessage(error))
    }
  }

  const handleDeleteEdge = async (record: KnowledgeEdge) => {
    try {
      await deleteKnowledgeEdge(record.id)
      messageApi.success('关联已删除')
      await refreshAll()
    } catch (error) {
      messageApi.error(getErrorMessage(error))
    }
  }

  const handleInitialize = async () => {
    const values = await initializeForm.validateFields()
    setInitializeSubmitting(true)
    try {
      const result = await initializeKnowledgeGraph(buildInitializePayload(values.sources, values.overwriteAuto))
      setInitializeResult(result)
      messageApi.success('已同步 AI 可参考的背景')
      await refreshAll()
    } catch (error) {
      messageApi.error(getErrorMessage(error))
    } finally {
      setInitializeSubmitting(false)
    }
  }

  const handleQuickInitialize = async () => {
    setInitializeSubmitting(true)
    try {
      const result = await initializeKnowledgeGraph(buildInitializePayload(
        ['goals', 'plans', 'skills', 'projects'],
        true,
      ))
      setInitializeResult(result)
      messageApi.success('已同步现有学习数据')
      await refreshAll()
    } catch (error) {
      messageApi.error(getErrorMessage(error))
    } finally {
      setInitializeSubmitting(false)
    }
  }

  const handleAcceptSuggestion = async (suggestion: KnowledgeSuggestion) => {
    setSuggestionSubmittingId(suggestion.id)
    try {
      const result = await acceptKnowledgeSuggestion(suggestion.id)
      messageApi.success(getSuggestionAcceptSuccessText(result))
      await refreshAll()
    } catch (error) {
      messageApi.error(getErrorMessage(error))
    } finally {
      setSuggestionSubmittingId(null)
    }
  }

  const handleRejectSuggestion = async (suggestion: KnowledgeSuggestion) => {
    setSuggestionSubmittingId(suggestion.id)
    try {
      await rejectKnowledgeSuggestion(suggestion.id)
      messageApi.success('已忽略该建议')
      await refreshAll()
    } catch (error) {
      messageApi.error(getErrorMessage(error))
    } finally {
      setSuggestionSubmittingId(null)
    }
  }

  const nodeColumns: ColumnsType<KnowledgeNode> = [
    {
      title: '名称',
      dataIndex: 'name',
      key: 'name',
      render: (value: string) => <Typography.Text strong>{value}</Typography.Text>,
    },
    {
      title: '类型',
      dataIndex: 'nodeType',
      key: 'nodeType',
      width: 120,
      render: (value: KnowledgeNodeType) => (
        <Tag color={NODE_TYPE_COLORS[value]}>{getNodeLabel(value)}</Tag>
      ),
    },
    {
      title: '稳定标识',
      dataIndex: 'slug',
      key: 'slug',
      width: 180,
      render: (value: string) => <Typography.Text code>{value}</Typography.Text>,
    },
    {
      title: '掌握度',
      dataIndex: 'masteryLevel',
      key: 'masteryLevel',
      width: 120,
      render: (value: KnowledgeMasteryLevel) => getMasteryLabel(value),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (value: KnowledgeNodeStatus) =>
        value === 'active' ? <Tag color="green">启用</Tag> : <Tag>归档</Tag>,
    },
    {
      title: '重要度',
      dataIndex: 'importance',
      key: 'importance',
      width: 90,
      sorter: (a, b) => a.importance - b.importance,
    },
    {
      title: '说明',
      dataIndex: 'description',
      key: 'description',
      ellipsis: true,
      render: (value: string | null) => value || '-',
    },
    {
      title: '操作',
      key: 'action',
      width: 160,
      render: (_, record) => (
        <Space size="small">
          <Button type="link" size="small" onClick={() => openEditNodeModal(record)}>
            编辑
          </Button>
          <Popconfirm
            title="删除背景"
            description={`确认删除 ${record.name}？`}
            okText="删除"
            cancelText="取消"
            okButtonProps={{ danger: true }}
            onConfirm={() => handleDeleteNode(record)}
          >
            <Button type="link" size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ]

  const edgeColumns: ColumnsType<KnowledgeEdge> = [
    {
      title: '关系类型',
      dataIndex: 'edgeType',
      key: 'edgeType',
      width: 140,
      render: (value: KnowledgeEdgeType) => <Tag color="blue">{getEdgeLabel(value)}</Tag>,
    },
    {
      title: '来源背景',
      dataIndex: 'sourceNodeId',
      key: 'sourceNodeId',
      render: (value: number) => nodeNameMap.get(value) || `#${value}`,
    },
    {
      title: '目标背景',
      dataIndex: 'targetNodeId',
      key: 'targetNodeId',
      render: (value: number) => nodeNameMap.get(value) || `#${value}`,
    },
    {
      title: '权重',
      dataIndex: 'weight',
      key: 'weight',
      width: 90,
    },
    {
      title: '说明',
      dataIndex: 'description',
      key: 'description',
      ellipsis: true,
      render: (value: string | null) => value || '-',
    },
    {
      title: '操作',
      key: 'action',
      width: 160,
      render: (_, record) => (
        <Space size="small">
          <Button type="link" size="small" onClick={() => openEditEdgeModal(record)}>
            编辑
          </Button>
          <Popconfirm
            title="删除关联"
            description={`确认删除 ${getEdgeLabel(record.edgeType)}？`}
            okText="删除"
            cancelText="取消"
            okButtonProps={{ danger: true }}
            onConfirm={() => handleDeleteEdge(record)}
          >
            <Button type="link" size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ]

  const renderContextGroup = (
    type: KnowledgeNodeType,
    emptyText: string,
  ) => {
    const groupNodes = goalContextNodes[type].filter((node) => node.nodeType !== 'goal')

    return (
      <Card
        title={getNodeLabel(type)}
        size="small"
        loading={previewLoading}
        styles={{ body: { minHeight: 132 } }}
      >
        {groupNodes.length > 0 ? (
          <Space direction="vertical" size={8} className="w-full">
            {groupNodes.slice(0, 4).map((node) => (
              <div key={node.id} className="rounded-md border border-slate-200 bg-white p-3">
                <Space direction="vertical" size={4} className="w-full">
                  <Space wrap>
                    <Typography.Text strong>{node.name}</Typography.Text>
                    <Tag color={NODE_TYPE_COLORS[node.nodeType]}>
                      {getMasteryLabel(node.masteryLevel)}
                    </Tag>
                  </Space>
                  <Typography.Text type="secondary">
                    {getNodeDisplayText(node)}
                  </Typography.Text>
                </Space>
              </div>
            ))}
            {groupNodes.length > 4 ? (
              <Typography.Text type="secondary">
                还有 {groupNodes.length - 4} 条上下文在高级管理中查看。
              </Typography.Text>
            ) : null}
          </Space>
        ) : (
          <Typography.Text type="secondary">{emptyText}</Typography.Text>
        )}
      </Card>
    )
  }

  return (
    <main className="min-h-screen bg-slate-50 px-6 py-8">
      {contextHolder}
      <div className="mx-auto max-w-7xl space-y-6">
        <section className="rounded-2xl bg-white p-6 shadow-sm">
          <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
            <Space direction="vertical" size={6}>
              <Typography.Title level={2} className="!mb-0">
                高级上下文调试
              </Typography.Title>
              <Typography.Text type="secondary">
                这里仅用于开发、排错和高级维护。日常使用请在 AI 教练聊天页确认 AI 想记下的内容。
              </Typography.Text>
            </Space>
            <Space wrap>
              <Button onClick={refreshAll} loading={loading}>
                刷新
              </Button>
              <Button type="primary" onClick={handleQuickInitialize} loading={initializeSubmitting}>
                同步现有学习数据
              </Button>
            </Space>
          </div>
        </section>

        {errorMessage ? (
          <Alert
            type="error"
            showIcon
            message="上下文调试数据加载失败"
            description={errorMessage}
            action={<Button size="small" onClick={loadData}>重试</Button>}
          />
        ) : null}

        <Row gutter={[16, 16]}>
          {coachReadyItems.map((item) => (
            <Col xs={24} sm={12} lg={6} key={item.label}>
              <Card loading={loading}>
                <Statistic title={item.label} value={item.value} />
                <Typography.Text type="secondary">{item.description}</Typography.Text>
              </Card>
            </Col>
          ))}
        </Row>

        <Card
          title="待确认建议"
          extra={
            suggestions.length > 0 ? (
              <Tag color="gold">{suggestions.length} 条待处理</Tag>
            ) : null
          }
          loading={loading}
        >
          {suggestions.length === 0 ? (
            <Empty description="暂无待确认建议。AI 教练在对话中发现新的卡点、资料或背景时，会先放到这里等你确认。" />
          ) : (
            <Row gutter={[12, 12]}>
              {suggestions.map((suggestion) => {
                const goalTitle = goals.find((goal) => goal.id === suggestion.goalId)?.title
                const submitting = suggestionSubmittingId === suggestion.id

                return (
                  <Col xs={24} lg={12} key={suggestion.id}>
                    <div className="h-full rounded-lg border border-slate-200 bg-white p-4">
                      <Space direction="vertical" size={10} className="w-full">
                        <Space wrap>
                          <Tag color={SUGGESTION_TYPE_COLORS[suggestion.suggestionType]}>
                            {getSuggestionTypeLabel(suggestion.suggestionType)}
                          </Tag>
                          {goalTitle ? <Tag color="green">{goalTitle}</Tag> : null}
                        </Space>
                        <Space direction="vertical" size={4} className="w-full">
                          <Typography.Text strong>{suggestion.title}</Typography.Text>
                          {suggestion.description ? (
                            <Typography.Text type="secondary">{suggestion.description}</Typography.Text>
                          ) : null}
                          <Typography.Text type="secondary">
                            将写入：{summarizeSuggestionPayload(suggestion)}
                          </Typography.Text>
                          {suggestion.reason ? (
                            <Typography.Text type="secondary">依据：{suggestion.reason}</Typography.Text>
                          ) : null}
                        </Space>
                        <Space wrap>
                          <Button
                            type="primary"
                            size="small"
                            loading={submitting}
                            onClick={() => handleAcceptSuggestion(suggestion)}
                          >
                            确认写入上下文
                          </Button>
                          <Button
                            size="small"
                            loading={submitting}
                            onClick={() => handleRejectSuggestion(suggestion)}
                          >
                            忽略
                          </Button>
                        </Space>
                        {suggestion.suggestionType === 'context_update' ? (
                          <Alert
                            type="info"
                            showIcon
                            message="将只更新学习画像"
                            description="确认后仅写入目标角色、背景、技能、弱点、学习偏好或简历快照这些白名单字段。"
                          />
                        ) : null}
                        {suggestion.suggestionType === 'goal_update' ? (
                          <Alert
                            type="info"
                            showIcon
                            message="将写入学习目标"
                            description="确认后会新增或更新学习目标，不会写入学习画像偏好字段。"
                          />
                        ) : null}
                        {suggestion.suggestionType === 'plan_update' ? (
                          <Alert
                            type="info"
                            showIcon
                            message="将新增学习计划"
                            description="确认后会创建学习计划和关联任务，不会把短期安排写入学习画像。"
                          />
                        ) : null}
                      </Space>
                    </div>
                  </Col>
                )
              })}
            </Row>
          )}
        </Card>

        <Row gutter={[16, 16]}>
          <Col xs={24} lg={16}>
            <Card
              title="当前目标上下文"
              extra={
                <Select
                  value={selectedGoalId ?? undefined}
                  onChange={(value) => setSelectedGoalId(value)}
                  options={goals.map((goal) => ({ value: goal.id, label: goal.title }))}
                  placeholder="选择学习目标"
                  style={{ minWidth: 240 }}
                />
              }
            >
              {goals.length === 0 ? (
                <Empty description="还没有学习目标。先在学习目标页创建一个目标。" />
              ) : (
                <Space direction="vertical" size={16} className="w-full">
                  {selectedGoal ? (
                    <Alert
                      type="info"
                      showIcon
                      message={selectedGoal.title}
                      description="AI 教练会优先读取这个目标已关联的技能、项目、卡点和资料，再生成计划或回答下一步建议。"
                    />
                  ) : null}

                  {previewError ? (
                    <Alert
                      type="warning"
                      showIcon
                      message={translatePreviewError(previewError)}
                      description={
                        <Space direction="vertical" size={8}>
                          <span>这通常表示目标是新建的，或者还没有同步到 AI 可参考的背景。</span>
                          <Button size="small" onClick={handleQuickInitialize} loading={initializeSubmitting}>
                            同步现有学习数据
                          </Button>
                        </Space>
                      }
                    />
                  ) : null}

                  <Row gutter={[12, 12]}>
                    <Col xs={24} md={12}>
                      {renderContextGroup('skill', '还没有关联技能背景。')}
                    </Col>
                    <Col xs={24} md={12}>
                      {renderContextGroup('project', '还没有关联项目证据。')}
                    </Col>
                    <Col xs={24} md={12}>
                      {renderContextGroup('weakness', '还没有记录这个目标上的具体卡点。')}
                    </Col>
                    <Col xs={24} md={12}>
                      {renderContextGroup('resource', '还没有为这个目标整理学习资料。')}
                    </Col>
                  </Row>

                  {readableMissingSignals.length > 0 ? (
                    <Alert
                      type="warning"
                      showIcon
                      message="AI 还缺少的背景"
                      description={
                        <Space direction="vertical" size={4}>
                          {readableMissingSignals.map((signal) => (
                            <span key={signal}>{signal}</span>
                          ))}
                        </Space>
                      }
                    />
                  ) : null}
                </Space>
              )}
            </Card>
          </Col>

          <Col xs={24} lg={8}>
            <Space direction="vertical" size={16} className="w-full">
              <Card title="AI 会如何使用">
                <Space direction="vertical" size={10} className="w-full">
                  {contextUseCases.map((item) => (
                    <Typography.Text key={item}>{item}</Typography.Text>
                  ))}
                </Space>
              </Card>

              <Card title="下一步建议" loading={previewLoading}>
                {goalNextPath ? (
                  <Space direction="vertical" size={12} className="w-full">
                    {goalNextPath.steps.length === 0 ? (
                      <Typography.Text type="secondary">
                        暂时没有明确路径。优先补充这个目标的卡点和学习资料，AI 的建议会更具体。
                      </Typography.Text>
                    ) : (
                      goalNextPath.steps.map((step, index) => (
                        <div key={step.nodeId} className="rounded-lg border border-slate-200 p-3">
                          <Space direction="vertical" size={4}>
                            <Typography.Text strong>
                              {index + 1}. {step.name}
                            </Typography.Text>
                            <Tag color={NODE_TYPE_COLORS[step.nodeType]}>
                              {getNodeLabel(step.nodeType)}
                            </Tag>
                            <Typography.Text type="secondary">{step.reason}</Typography.Text>
                            {step.relatedWeaknesses.length > 0 ? (
                              <Typography.Text>
                                相关卡点：{step.relatedWeaknesses.join('、')}
                              </Typography.Text>
                            ) : null}
                            {step.recommendedResources.length > 0 ? (
                              <Typography.Text>
                                可参考：{step.recommendedResources.join('、')}
                              </Typography.Text>
                            ) : null}
                          </Space>
                        </div>
                      ))
                    )}
                  </Space>
                ) : (
                  <Typography.Text type="secondary">
                    选择目标后查看 AI 目前能给出的下一步建议。
                  </Typography.Text>
                )}
              </Card>
            </Space>
          </Col>
        </Row>

        <Collapse
          items={[
            {
              key: 'advanced',
              label: '高级管理',
              children: (
                <Tabs
                  items={[
                    {
                      key: 'nodes',
                      label: '背景条目',
                      children: (
                        <>
                          <div className="mb-4 flex justify-end">
                            <Button type="primary" onClick={openCreateNodeModal}>
                              新增背景
                            </Button>
                          </div>
                          <Table<KnowledgeNode>
                            rowKey="id"
                            columns={nodeColumns}
                            dataSource={nodes}
                            loading={loading}
                            pagination={{ pageSize: 10 }}
                          />
                        </>
                      ),
                    },
                    {
                      key: 'edges',
                      label: '上下文关联',
                      children: (
                        <>
                          <div className="mb-4 flex justify-end">
                            <Button type="primary" onClick={openCreateEdgeModal}>
                              新增关联
                            </Button>
                          </div>
                          <Table<KnowledgeEdge>
                            rowKey="id"
                            columns={edgeColumns}
                            dataSource={edges}
                            loading={loading}
                            pagination={{ pageSize: 10 }}
                          />
                        </>
                      ),
                    },
                    {
                      key: 'initialize',
                      label: '同步设置',
                      children: (
                        <div className="space-y-4">
                          <Typography.Paragraph type="secondary">
                            从学习目标、学习计划/任务、技能列表和项目数据同步 AI 可参考的背景。系统只补齐和更新自动生成内容，不会删除你手工维护的背景。
                          </Typography.Paragraph>
                          <Form<InitializeFormValues>
                            form={initializeForm}
                            layout="vertical"
                            initialValues={{
                              sources: ['goals', 'plans', 'skills', 'projects'],
                              overwriteAuto: true,
                            }}
                          >
                            <Form.Item label="同步来源" name="sources">
                              <Checkbox.Group
                                options={[
                                  { label: '学习目标', value: 'goals' },
                                  { label: '学习计划/任务', value: 'plans' },
                                  { label: '技能列表', value: 'skills' },
                                  { label: '项目数据', value: 'projects' },
                                ]}
                              />
                            </Form.Item>
                            <Form.Item label="更新系统生成内容" name="overwriteAuto" valuePropName="checked">
                              <Checkbox>允许更新系统自动生成的背景和关联</Checkbox>
                            </Form.Item>
                            <Space>
                              <Button type="primary" onClick={handleInitialize} loading={initializeSubmitting}>
                                执行同步
                              </Button>
                            </Space>
                          </Form>

                          {initializeResult ? (
                            <Alert
                              type="success"
                              showIcon
                              message="最近一次同步结果"
                              description={
                                <Space direction="vertical" size={4}>
                                  <span>背景：创建 {initializeResult.nodeSummary.created}，更新 {initializeResult.nodeSummary.updated}，跳过 {initializeResult.nodeSummary.skipped}</span>
                                  <span>关联：创建 {initializeResult.edgeSummary.created}，更新 {initializeResult.edgeSummary.updated}，跳过 {initializeResult.edgeSummary.skipped}</span>
                                  <span>来源：{initializeResult.sources.join(', ') || '-'}</span>
                                </Space>
                              }
                            />
                          ) : null}
                        </div>
                      ),
                    },
                  ]}
                />
              ),
            },
          ]}
        />
      </div>

      <Modal
        title={editingNode ? '编辑背景' : '新增背景'}
        open={nodeModalOpen}
        onCancel={closeNodeModal}
        onOk={handleNodeSubmit}
        confirmLoading={nodeSubmitting}
        afterOpenChange={handleNodeModalOpenChange}
        destroyOnClose
        okText="保存"
        cancelText="取消"
      >
        <Form<NodeFormValues> form={nodeForm} layout="vertical" preserve={false}>
          <Form.Item label="名称" name="name" rules={[{ required: true, message: '请输入名称' }]}>
            <Input />
          </Form.Item>
          <Form.Item label="类型" name="nodeType" rules={[{ required: true, message: '请选择类型' }]}>
            <Select options={NODE_TYPE_OPTIONS} />
          </Form.Item>
          <Form.Item label="稳定标识" name="slug" rules={[{ required: true, message: '请输入稳定标识' }]}>
            <Input placeholder="例如 skill-python" />
          </Form.Item>
          <Form.Item label="说明" name="description">
            <Input.TextArea autoSize={{ minRows: 2, maxRows: 4 }} />
          </Form.Item>
          <Form.Item label="状态" name="status">
            <Select options={NODE_STATUS_OPTIONS} />
          </Form.Item>
          <Form.Item label="掌握度" name="masteryLevel">
            <Select options={MASTERY_OPTIONS} />
          </Form.Item>
          <Form.Item label="重要度" name="importance">
            <InputNumber min={0} max={100} className="w-full" />
          </Form.Item>
          <Form.Item label="附加数据(JSON)" name="metadata">
            <Input.TextArea autoSize={{ minRows: 4, maxRows: 8 }} placeholder='{"source":"manual"}' />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={editingEdge ? '编辑关联' : '新增关联'}
        open={edgeModalOpen}
        onCancel={closeEdgeModal}
        onOk={handleEdgeSubmit}
        confirmLoading={edgeSubmitting}
        afterOpenChange={handleEdgeModalOpenChange}
        destroyOnClose
        okText="保存"
        cancelText="取消"
      >
        <Form<EdgeFormValues> form={edgeForm} layout="vertical" preserve={false}>
          <Form.Item label="来源背景" name="sourceNodeId" rules={[{ required: true, message: '请选择来源背景' }]}>
            <Select
              showSearch
              optionFilterProp="label"
              options={nodes.map((node) => ({ value: node.id, label: `${node.name} (${getNodeLabel(node.nodeType)})` }))}
            />
          </Form.Item>
          <Form.Item label="目标背景" name="targetNodeId" rules={[{ required: true, message: '请选择目标背景' }]}>
            <Select
              showSearch
              optionFilterProp="label"
              options={nodes.map((node) => ({ value: node.id, label: `${node.name} (${getNodeLabel(node.nodeType)})` }))}
            />
          </Form.Item>
          <Form.Item label="关系类型" name="edgeType" rules={[{ required: true, message: '请选择关系类型' }]}>
            <Select options={EDGE_TYPE_OPTIONS} />
          </Form.Item>
          <Form.Item label="权重" name="weight">
            <InputNumber min={0} max={100} className="w-full" />
          </Form.Item>
          <Form.Item label="说明" name="description">
            <Input.TextArea autoSize={{ minRows: 2, maxRows: 4 }} />
          </Form.Item>
          <Form.Item label="附加数据(JSON)" name="metadata">
            <Input.TextArea autoSize={{ minRows: 4, maxRows: 8 }} placeholder='{"source":"manual"}' />
          </Form.Item>
        </Form>
      </Modal>
    </main>
  )
}
