import { adminFetch } from './admin'

export interface LearningProfile {
  id: number
  targetRole: string
  backgroundSummary: string
  skillSummary: string
  weaknessSummary: string
  learningPreference: string
  resumeSnapshot: string
}

export interface LearningGoal {
  id: number
  title: string
  description: string
  goalType: string
  priority: number
  deadline: string | null
  status: string
}

export type InterviewReviewStatus =
  | 'draft'
  | 'parsing'
  | 'ready'
  | 'analyzing'
  | 'completed'
  | 'failed'

export interface InterviewReviewQuestion {
  id?: number
  sortOrder: number
  question: string
  answer: string
  questionType: InterviewQuestionType
  questionTypeSource: 'model' | 'user'
  analysis?: InterviewReviewQuestionAnalysis | null
  referenceAnswer?: string | null
  referenceAnswerGeneratedAt?: string | null
}

export type InterviewQuestionType =
  | 'project_experience'
  | 'internship_experience'
  | 'general_technical'
  | 'mixed'

export interface InterviewReviewQuestionAnalysis {
  score: number
  scoreRationale: string
  answerEvidence: string[]
  understanding: string
  strengths: string[]
  weaknesses: string[]
  improvementAdvice: string[]
  missingKeyPoints: string[]
  summary: string
  findings: string[]
  improvementFramework: string[]
  keyPoints: string[]
  evidenceCitationIds?: number[]
  evidenceCitationKeys?: string[]
  personalEvidenceStatus: 'supported' | 'conflict' | 'missing'
  questionType: InterviewQuestionType
  questionTypeSource: 'model' | 'user'
  retrievalStatus: 'hit' | 'no_match' | 'unavailable'
  evidenceUsage: 'used' | 'discarded' | 'not_applicable'
}

export interface InterviewReviewCitation {
  id: number
  questionId: number | null
  scopeKey: string
  sourceType: 'answer' | 'resume' | 'notion' | 'ai_general' | string
  sourceKey: string
  sourceTitle: string
  sourceUrl: string | null
  notionPageId?: string | null
  sourceLastEditedAt?: string | null
  contentHash?: string | null
  retrievedAt?: string
}

export interface InterviewReviewReportBullet {
  title: string
  description: string
  citationIds?: number[]
  citationKeys?: string[]
}

export type InterviewReviewFindingStatus =
  | 'candidate'
  | 'confirmed'
  | 'improving'
  | 'recurred'
  | 'evidence_sufficient'

export interface InterviewReviewFinding {
  fingerprint: string
  title: string
  observation: string
  evidenceQuestionIds: number[]
  evidenceCitationKeys: string[]
  status: InterviewReviewFindingStatus | string
}

export interface InterviewReviewReport {
  averageScore: number
  overallSummary: string
  reportMarkdown?: string
  expressionHabits: string[]
  thinkingStrengths: string[]
  thinkingWeaknesses: string[]
  historicalProgress: string[]
  persistentProblems: string[]
  newFindings: string[]
  findings: InterviewReviewFinding[]
  strengths: InterviewReviewReportBullet[]
  risks: InterviewReviewReportBullet[]
  actionSuggestionIds: number[]
}

export type InterviewReviewActionType = 'goal_update' | 'plan_update'

export type InterviewReviewActionStatus = 'pending' | 'accepted' | 'rejected' | 'expired'

export interface InterviewReviewActionEvidence {
  questionIds?: number[]
  citationKeys?: string[]
}

export interface InterviewReviewAction {
  id: number
  reviewId: number
  findingFingerprint: string
  actionType: InterviewReviewActionType | string
  status: InterviewReviewActionStatus | string
  goalId: number | null
  title: string
  description: string | null
  reason: string | null
  payload: Record<string, unknown>
  evidence: InterviewReviewActionEvidence | null
  resolvedAt: string | null
  createdAt: string
  updatedAt: string
}

export interface InterviewReviewActionAcceptResult {
  action: InterviewReviewAction
  applied: {
    goal?: number
    plan?: number
    tasks?: number[]
  }
}

export interface InterviewReferenceAnswerResponse {
  questionId: number
  referenceAnswer: string
  generatedAt: string
  citations: Array<Pick<InterviewReviewCitation, 'id' | 'sourceType' | 'sourceTitle' | 'sourceUrl'>>
}

export interface InterviewResumeSummary {
  targetRole?: string
  skills: string[]
  experiences: Array<Record<string, unknown>>
  projects: Array<Record<string, unknown>>
}

export interface InterviewReviewListItem {
  id: number
  title: string
  company: string
  position: string
  interviewRound: string
  interviewDate: string | null
  status: InterviewReviewStatus | string
  knowledgeStatus: string
  questionCount: number
  pendingActionCount: number
  updatedAt: string
}

export interface InterviewReviewListResponse {
  items: InterviewReviewListItem[]
  page: number
  pageSize: number
  total: number
}

export interface InterviewReviewBatchDeleteResponse {
  ids: number[]
  count: number
}

export interface InterviewReviewDraft {
  id: number
  title: string
  company: string
  position: string
  interviewRound: string
  interviewDate: string | null
  status: InterviewReviewStatus | string
  failureStage: string | null
  failureMessage: string | null
  jdSummary: string | null
  resumeSummary: InterviewResumeSummary | null
  questions: InterviewReviewQuestion[]
  knowledgeStatus?: string
  report?: InterviewReviewReport | null
  citations?: InterviewReviewCitation[]
  actions?: InterviewReviewAction[]
  updatedAt?: string
}

export interface InterviewReviewParseResponse {
  id: number
  status: 'ready' | 'failed' | string
  jdSummary: string | null
  resumeSummary: InterviewResumeSummary | null
  questions: InterviewReviewQuestion[]
}

export interface InterviewReviewAnalysisStartResponse {
  id: number
  status: 'analyzing' | string
}

export interface InterviewReviewMetadataPayload {
  title: string
  company?: string
  position?: string
  interviewRound?: string
  interviewDate?: string | null
}

export interface InterviewReviewDraftPayload extends InterviewReviewMetadataPayload {
  jdSummary?: string | null
  resumeSummary?: InterviewResumeSummary | null
  questions: InterviewReviewQuestion[]
}

export type ResumeStatus = 'processing' | 'ready' | 'failed'

export interface ResumeDocument {
  id: number
  version: number
  filename: string
  sizeBytes: number
  status: ResumeStatus | string
  chunkCount: number
  failureMessage?: string | null
  updatedAt: string
}

export function getCurrentResume(): Promise<ResumeDocument | null> {
  return adminFetch<ResumeDocument | null>('/api/private/learning/resume', {
    cache: 'no-store',
  })
}

export function uploadCurrentResume(file: File): Promise<{ id: number; status: ResumeStatus | string; version: number }> {
  const formData = new FormData()
  formData.append('resume', file)
  return adminFetch<{ id: number; status: ResumeStatus | string; version: number }>(
    '/api/private/learning/resume',
    { method: 'PUT', body: formData },
  )
}

export function listInterviewReviews(params: {
  page?: number
  pageSize?: number
  status?: string
  keyword?: string
} = {}): Promise<InterviewReviewListResponse> {
  const query = new URLSearchParams()
  if (params.page) query.set('page', String(params.page))
  if (params.pageSize) query.set('pageSize', String(params.pageSize))
  if (params.status) query.set('status', params.status)
  if (params.keyword) query.set('keyword', params.keyword)
  const suffix = query.toString() ? `?${query.toString()}` : ''
  return adminFetch<InterviewReviewListResponse>(
    `/api/private/learning/interview-reviews${suffix}`,
    { cache: 'no-store' },
  )
}

export function batchDeleteInterviewReviews(ids: number[]): Promise<InterviewReviewBatchDeleteResponse> {
  return adminFetch<InterviewReviewBatchDeleteResponse>('/api/private/learning/interview-reviews/batch-delete', {
    method: 'POST',
    body: JSON.stringify({ ids }),
  })
}

export function createInterviewReview(
  payload: InterviewReviewMetadataPayload,
): Promise<InterviewReviewDraft> {
  return adminFetch<InterviewReviewDraft>('/api/private/learning/interview-reviews', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function getInterviewReview(id: number): Promise<InterviewReviewDraft> {
  return adminFetch<InterviewReviewDraft>(
    `/api/private/learning/interview-reviews/${id}`,
    { cache: 'no-store' },
  )
}

export function generateInterviewReferenceAnswer(
  reviewId: number,
  questionId: number,
): Promise<InterviewReferenceAnswerResponse> {
  return adminFetch<InterviewReferenceAnswerResponse>(
    `/api/private/learning/interview-reviews/${reviewId}/questions/${questionId}/reference-answer`,
    { method: 'POST' },
  )
}

export function analyzeInterviewReview(id: number): Promise<InterviewReviewAnalysisStartResponse> {
  return adminFetch<InterviewReviewAnalysisStartResponse>(
    `/api/private/learning/interview-reviews/${id}/analyze`,
    { method: 'POST' },
  )
}

export function retryInterviewReview(id: number): Promise<InterviewReviewAnalysisStartResponse> {
  return adminFetch<InterviewReviewAnalysisStartResponse>(
    `/api/private/learning/interview-reviews/${id}/retry`,
    { method: 'POST' },
  )
}

export function parseInterviewReviewMaterials(
  id: number,
  qaDocument: File,
  jdText?: string,
): Promise<InterviewReviewParseResponse> {
  const formData = new FormData()
  formData.append('qaDocument', qaDocument)
  if (jdText?.trim()) formData.append('jdText', jdText.trim())
  return adminFetch<InterviewReviewParseResponse>(
    `/api/private/learning/interview-reviews/${id}/materials/parse`,
    { method: 'POST', body: formData },
  )
}

export function updateInterviewReviewDraft(
  id: number,
  payload: InterviewReviewDraftPayload,
): Promise<InterviewReviewDraft> {
  return adminFetch<InterviewReviewDraft>(
    `/api/private/learning/interview-reviews/${id}/draft`,
    { method: 'PUT', body: JSON.stringify(payload) },
  )
}

export function acceptInterviewReviewAction(
  reviewId: number,
  actionId: number,
  payload?: { editedPayload?: Record<string, unknown>; note?: string },
): Promise<InterviewReviewActionAcceptResult> {
  return adminFetch<InterviewReviewActionAcceptResult>(
    `/api/private/learning/interview-reviews/${reviewId}/actions/${actionId}/accept`,
    {
      method: 'POST',
      body: JSON.stringify(payload ?? {}),
    },
  )
}

export function rejectInterviewReviewAction(
  reviewId: number,
  actionId: number,
  payload?: { reason?: string },
): Promise<InterviewReviewAction> {
  return adminFetch<InterviewReviewAction>(
    `/api/private/learning/interview-reviews/${reviewId}/actions/${actionId}/reject`,
    {
      method: 'POST',
      body: JSON.stringify(payload ?? {}),
    },
  )
}

export function getLearningProfile(): Promise<LearningProfile> {
  return adminFetch<LearningProfile>('/api/private/learning/profile', {
    cache: 'no-store',
  })
}

export function updateLearningProfile(data: Partial<LearningProfile>): Promise<LearningProfile> {
  return adminFetch<LearningProfile>('/api/private/learning/profile', {
    method: 'PUT',
    body: JSON.stringify(data),
  })
}

export function getLearningGoals(): Promise<LearningGoal[]> {
  return adminFetch<LearningGoal[]>('/api/private/learning/goals', {
    cache: 'no-store',
  })
}

export function createLearningGoal(data: Partial<LearningGoal>): Promise<LearningGoal> {
  return adminFetch<LearningGoal>('/api/private/learning/goals', {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

export function updateLearningGoal(id: number, data: Partial<LearningGoal>): Promise<LearningGoal> {
  return adminFetch<LearningGoal>(`/api/private/learning/goals/${id}`, {
    method: 'PUT',
    body: JSON.stringify(data),
  })
}

export function deleteLearningGoal(id: number): Promise<{ id: number }> {
  return adminFetch<{ id: number }>(`/api/private/learning/goals/${id}`, {
    method: 'DELETE',
  })
}

export interface LearningPlan {
  id: number
  goalId: number | null
  title: string
  description: string
  source: string
  status: string
  startDate: string | null
  endDate: string | null
  totalTasks: number
  completedTasks: number
}

export interface LearningTask {
  id: number
  planId: number
  title: string
  description: string
  taskType: string
  status: string
  priority: number
  estimatedMinutes: number
  actualMinutes: number
  dueDate: string | null
  completedAt: string | null
  sortOrder: number
}

export interface LearningProgress {
  id: number
  taskId: number
  minutesSpent: number
  note: string
  loggedAt: string
}

export interface GeneratedPlan {
  plan: {
    title: string
    description: string
    startDate: string
    endDate: string
  }
  tasks: {
    title: string
    description: string
    taskType: string
    estimatedMinutes: number
    sortOrder: number
  }[]
}

export function getLearningPlans(): Promise<LearningPlan[]> {
  return adminFetch<LearningPlan[]>('/api/private/learning/plans', {
    cache: 'no-store',
  })
}

export function createLearningPlan(data: Partial<LearningPlan>): Promise<LearningPlan> {
  return adminFetch<LearningPlan>('/api/private/learning/plans', {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

export function updateLearningPlan(id: number, data: Partial<LearningPlan>): Promise<LearningPlan> {
  return adminFetch<LearningPlan>(`/api/private/learning/plans/${id}`, {
    method: 'PUT',
    body: JSON.stringify(data),
  })
}

export function deleteLearningPlan(id: number): Promise<{ id: number }> {
  return adminFetch<{ id: number }>(`/api/private/learning/plans/${id}`, {
    method: 'DELETE',
  })
}

export function generateLearningPlan(goalId: number, preferences?: string): Promise<GeneratedPlan> {
  return adminFetch<GeneratedPlan>('/api/private/learning/plans/generate', {
    method: 'POST',
    body: JSON.stringify({ goalId, preferences }),
  })
}

export function getPlanTasks(planId: number): Promise<LearningTask[]> {
  return adminFetch<LearningTask[]>(`/api/private/learning/plans/${planId}/tasks`, {
    cache: 'no-store',
  })
}

export function createTask(planId: number, data: Partial<LearningTask>): Promise<LearningTask> {
  return adminFetch<LearningTask>(`/api/private/learning/plans/${planId}/tasks`, {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

export function updateTask(id: number, data: Partial<LearningTask>): Promise<LearningTask> {
  return adminFetch<LearningTask>(`/api/private/learning/tasks/${id}`, {
    method: 'PUT',
    body: JSON.stringify(data),
  })
}

export function deleteTask(id: number): Promise<{ id: number }> {
  return adminFetch<{ id: number }>(`/api/private/learning/tasks/${id}`, {
    method: 'DELETE',
  })
}

export function getTaskProgress(taskId: number): Promise<LearningProgress[]> {
  return adminFetch<LearningProgress[]>(`/api/private/learning/tasks/${taskId}/progress`, {
    cache: 'no-store',
  })
}

export function logTaskProgress(taskId: number, data: { minutesSpent: number; note?: string }): Promise<LearningProgress> {
  return adminFetch<LearningProgress>(`/api/private/learning/tasks/${taskId}/progress`, {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

export interface AgentConversation {
  id: number
  title: string
  status: string
  createdAt: string
  updatedAt: string
}

export interface AgentHistoryMessage {
  id: number
  role: 'user' | 'assistant' | 'system' | 'tool'
  content: string
  toolCalls?: Array<Record<string, unknown>> | null
  createdAt: string
}

export interface AgentHistoryResponse {
  messages: AgentHistoryMessage[]
  hasMore?: boolean
  nextBeforeId?: number | null
}

export type KnowledgeNodeType =
  | 'skill'
  | 'concept'
  | 'project'
  | 'goal'
  | 'weakness'
  | 'resource'

export type KnowledgeNodeStatus = 'active' | 'archived'

export type KnowledgeMasteryLevel =
  | 'unknown'
  | 'learning'
  | 'familiar'
  | 'proficient'

export type KnowledgeEdgeType =
  | 'depends_on'
  | 'contains'
  | 'supports_goal'
  | 'used_in_project'
  | 'has_weakness'
  | 'recommended_resource'
  | 'next_step'
  | 'proves'

export type KnowledgeSuggestionType =
  | 'weakness'
  | 'resource'
  | 'context_update'
  | 'edge'
  | 'goal_update'
  | 'plan_update'

export type KnowledgeSuggestionStatus =
  | 'pending'
  | 'accepted'
  | 'rejected'
  | 'expired'

export interface KnowledgeNode {
  id: number
  nodeType: KnowledgeNodeType
  name: string
  slug: string
  description: string | null
  status: KnowledgeNodeStatus
  masteryLevel: KnowledgeMasteryLevel
  importance: number
  metadata: Record<string, unknown>
  createdAt: string
  updatedAt: string
}

export interface KnowledgeEdge {
  id: number
  sourceNodeId: number
  targetNodeId: number
  edgeType: KnowledgeEdgeType
  weight: number
  description: string | null
  metadata: Record<string, unknown>
  createdAt: string
  updatedAt: string
}

export interface KnowledgeSummary {
  nodeCount: number
  edgeCount: number
  goalCount: number
  weaknessCount: number
  resourceCount: number
  coverage: {
    goalsLinked: number
    skillsLinked: number
    projectsLinked: number
  }
}

export interface KnowledgeGoalGraph {
  goal: {
    id: number
    title: string
  }
  nodes: KnowledgeNode[]
  edges: KnowledgeEdge[]
  missingSignals: string[]
}

export interface KnowledgeGoalNextPath {
  goal: {
    id: number
    title: string
  }
  steps: Array<{
    nodeId: number
    name: string
    nodeType: KnowledgeNodeType
    reason: string
    relatedWeaknesses: string[]
    recommendedResources: string[]
  }>
}

export interface KnowledgeInitializeResult {
  nodeSummary: {
    created: number
    updated: number
    skipped: number
  }
  edgeSummary: {
    created: number
    updated: number
    skipped: number
  }
  sources: string[]
}

export interface KnowledgeNodePayload {
  nodeType: KnowledgeNodeType
  name: string
  slug: string
  description?: string | null
  status?: KnowledgeNodeStatus
  masteryLevel?: KnowledgeMasteryLevel
  importance?: number
  metadata?: Record<string, unknown>
}

export interface KnowledgeEdgePayload {
  sourceNodeId: number
  targetNodeId: number
  edgeType: KnowledgeEdgeType
  weight?: number
  description?: string | null
  metadata?: Record<string, unknown>
}

export interface KnowledgeInitializePayload {
  sources?: Array<'goals' | 'plans' | 'skills' | 'projects'>
  overwriteAuto?: boolean
}

export interface KnowledgeSuggestion {
  id: number
  suggestionType: KnowledgeSuggestionType
  status: KnowledgeSuggestionStatus
  goalId: number | null
  sourceConversationId: number | null
  sourceMessageId: number | null
  title: string
  description: string | null
  payload: Record<string, unknown>
  reason: string | null
  createdAt: string
  updatedAt: string
  resolvedAt: string | null
}

export interface KnowledgeSuggestionAcceptResult {
  id: number
  status: 'accepted'
  resolvedAt: string
  applied: {
    nodes: KnowledgeNode[]
    edges: KnowledgeEdge[]
    profileUpdates: Array<{
      field: string
      oldValue: string | null
      newValue: string | null
    }>
    goal: LearningGoal | null
    plan: LearningPlan | null
    tasks: LearningTask[]
  }
}

export function getAgentConversations(): Promise<AgentConversation[]> {
  return adminFetch<AgentConversation[]>('/api/private/agent/conversations', {
    cache: 'no-store',
  })
}

export function deleteAgentConversation(id: number): Promise<{ id: number }> {
  return adminFetch<{ id: number }>(`/api/private/agent/conversations/${id}`, {
    method: 'DELETE',
  })
}

export function getAgentConversationHistory(
  conversationId: number,
  params?: { limit?: number; beforeId?: number | null },
): Promise<AgentHistoryResponse> {
  const search = new URLSearchParams()

  if (params?.limit) {
    search.set('limit', String(params.limit))
  }

  if (params?.beforeId) {
    search.set('before_id', String(params.beforeId))
  }

  const query = search.toString()
  return adminFetch<AgentHistoryResponse>(
    `/api/private/agent/conversations/${conversationId}/history${query ? `?${query}` : ''}`,
  )
}

export function getKnowledgeNodes(params?: {
  nodeType?: KnowledgeNodeType
  status?: KnowledgeNodeStatus
  keyword?: string
}): Promise<KnowledgeNode[]> {
  const search = new URLSearchParams()
  if (params?.nodeType) search.set('nodeType', params.nodeType)
  if (params?.status) search.set('status', params.status)
  if (params?.keyword) search.set('keyword', params.keyword)
  const query = search.toString()
  return adminFetch<KnowledgeNode[]>(
    `/api/private/learning/knowledge/nodes${query ? `?${query}` : ''}`,
    { cache: 'no-store' },
  )
}

export function createKnowledgeNode(payload: KnowledgeNodePayload): Promise<KnowledgeNode> {
  return adminFetch<KnowledgeNode>('/api/private/learning/knowledge/nodes', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function updateKnowledgeNode(
  id: number,
  payload: Partial<KnowledgeNodePayload>,
): Promise<KnowledgeNode> {
  return adminFetch<KnowledgeNode>(`/api/private/learning/knowledge/nodes/${id}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  })
}

export function deleteKnowledgeNode(id: number): Promise<{ id: number }> {
  return adminFetch<{ id: number }>(`/api/private/learning/knowledge/nodes/${id}`, {
    method: 'DELETE',
  })
}

export function getKnowledgeEdges(params?: {
  edgeType?: KnowledgeEdgeType
  sourceNodeId?: number
  targetNodeId?: number
}): Promise<KnowledgeEdge[]> {
  const search = new URLSearchParams()
  if (params?.edgeType) search.set('edgeType', params.edgeType)
  if (params?.sourceNodeId) search.set('sourceNodeId', String(params.sourceNodeId))
  if (params?.targetNodeId) search.set('targetNodeId', String(params.targetNodeId))
  const query = search.toString()
  return adminFetch<KnowledgeEdge[]>(
    `/api/private/learning/knowledge/edges${query ? `?${query}` : ''}`,
    { cache: 'no-store' },
  )
}

export function createKnowledgeEdge(payload: KnowledgeEdgePayload): Promise<KnowledgeEdge> {
  return adminFetch<KnowledgeEdge>('/api/private/learning/knowledge/edges', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function updateKnowledgeEdge(
  id: number,
  payload: Partial<KnowledgeEdgePayload>,
): Promise<KnowledgeEdge> {
  return adminFetch<KnowledgeEdge>(`/api/private/learning/knowledge/edges/${id}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  })
}

export function deleteKnowledgeEdge(id: number): Promise<{ id: number }> {
  return adminFetch<{ id: number }>(`/api/private/learning/knowledge/edges/${id}`, {
    method: 'DELETE',
  })
}

export function initializeKnowledgeGraph(
  payload?: KnowledgeInitializePayload,
): Promise<KnowledgeInitializeResult> {
  return adminFetch<KnowledgeInitializeResult>('/api/private/learning/knowledge/initialize', {
    method: 'POST',
    body: JSON.stringify(payload ?? {}),
  })
}

export function getKnowledgeSummary(): Promise<KnowledgeSummary> {
  return adminFetch<KnowledgeSummary>('/api/private/learning/knowledge/summary', {
    cache: 'no-store',
  })
}

export function getKnowledgeGoalGraph(goalId: number): Promise<KnowledgeGoalGraph> {
  return adminFetch<KnowledgeGoalGraph>(`/api/private/learning/knowledge/goals/${goalId}/graph`, {
    cache: 'no-store',
  })
}

export function getKnowledgeGoalNextPath(goalId: number): Promise<KnowledgeGoalNextPath> {
  return adminFetch<KnowledgeGoalNextPath>(`/api/private/learning/knowledge/goals/${goalId}/next-path`, {
    cache: 'no-store',
  })
}

export function getKnowledgeSuggestions(params?: {
  status?: KnowledgeSuggestionStatus
  suggestionType?: KnowledgeSuggestionType
  goalId?: number
  conversationId?: number
}): Promise<KnowledgeSuggestion[]> {
  const search = new URLSearchParams()
  if (params?.status) search.set('status', params.status)
  if (params?.suggestionType) search.set('suggestionType', params.suggestionType)
  if (params?.goalId) search.set('goalId', String(params.goalId))
  if (params?.conversationId) search.set('conversationId', String(params.conversationId))
  const query = search.toString()
  return adminFetch<KnowledgeSuggestion[]>(
    `/api/private/learning/knowledge/suggestions${query ? `?${query}` : ''}`,
    { cache: 'no-store' },
  )
}

export function acceptKnowledgeSuggestion(
  id: number,
  payload?: { editedPayload?: Record<string, unknown>; note?: string },
): Promise<KnowledgeSuggestionAcceptResult> {
  return adminFetch<KnowledgeSuggestionAcceptResult>(
    `/api/private/learning/knowledge/suggestions/${id}/accept`,
    {
      method: 'POST',
      body: JSON.stringify(payload ?? {}),
    },
  )
}

export function rejectKnowledgeSuggestion(
  id: number,
  payload?: { reason?: string },
): Promise<{ id: number; status: 'rejected'; resolvedAt: string }> {
  return adminFetch<{ id: number; status: 'rejected'; resolvedAt: string }>(
    `/api/private/learning/knowledge/suggestions/${id}/reject`,
    {
      method: 'POST',
      body: JSON.stringify(payload ?? {}),
    },
  )
}

export type MemoryFindingStatus =
  | 'active'
  | 'improved'
  | 'regressed'
  | 'archived'
  | 'invalid'
  | 'merged'

export type MemorySubjectType =
  | 'finding'
  | 'strength'
  | 'behavior_signal'
  | 'communication_pattern'
  | 'thinking_pattern'

export type MemoryEventType = 'REVIEW_APPLY' | 'REVIEW_REPLACE' | 'REVIEW_DELETE'
export type MemoryEventStatus = 'all' | 'effective' | 'superseded' | 'invalidated'
export type MemoryCorrectionType = 'MARK_INVALID' | 'ARCHIVE' | 'MERGE' | 'RESTORE'
export type MemoryCorrectionTargetType = 'finding' | 'topic_mastery' | 'memory_event'

export interface MemoryTopic {
  topicKey: string
  topicLabel: string
  masteryScore: number
  confidence: number
  trend: string
  status: string
  timesSeen: number
  evidenceCount: number
  firstSeenAt: string | null
  lastSeenAt: string | null
  lastEventId: number | null
}

export interface MemoryFinding {
  canonicalFingerprint: string
  subjectType: MemorySubjectType | string
  title: string
  observation: string
  status: MemoryFindingStatus | string
  severity: string
  confidence: number
  timesSeen: number
  evidenceCount: number
  aliases: string[]
  mergedIntoFingerprint: string | null
  firstSeenAt: string | null
  lastSeenAt: string | null
  lastEventId: number | null
}

export interface MemoryProfileResponse {
  topics: MemoryTopic[]
  findings: MemoryFinding[]
  page: number
  pageSize: number
  totalTopics: number
  totalFindings: number
  projectionVersion: number
  replayedAt: string
}

export interface MemoryEvent {
  eventId: number
  ownerSequence: number
  reviewId: number
  eventType: MemoryEventType | string
  eventStatus: string
  normalizedInputHash: string
  memorySchemaVersion: string
  candidateCount: number
  acceptedCandidateCount: number
  rejectedCandidateCount: number
  validationSummary: Record<string, unknown> | null
  createdAt: string
  supersededByEventId?: number | null
}

export interface MemoryCorrection {
  correctionEventId: number
  ownerSequence: number
  correctionType: MemoryCorrectionType | string
  targetType: MemoryCorrectionTargetType | string
  targetKey: string
  mergeTargetFingerprint: string | null
  reversalOfCorrectionEventId: number | null
  reason: string
  createdAt: string
}

export interface MemoryPage<T> {
  items: T[]
  page: number
  pageSize: number
  total: number
}

export function getMemoryProfile(params: {
  topicKey?: string
  findingStatus?: MemoryFindingStatus
  subjectType?: MemorySubjectType
  page?: number
  pageSize?: number
  include?: string
} = {}): Promise<MemoryProfileResponse> {
  const search = new URLSearchParams()
  if (params.topicKey) search.set('topicKey', params.topicKey)
  if (params.findingStatus) search.set('findingStatus', params.findingStatus)
  if (params.subjectType) search.set('subjectType', params.subjectType)
  if (params.page) search.set('page', String(params.page))
  if (params.pageSize) search.set('pageSize', String(params.pageSize))
  if (params.include) search.set('include', params.include)
  const query = search.toString()
  return adminFetch<MemoryProfileResponse>(
    `/api/private/learning/memory/profile${query ? `?${query}` : ''}`,
    { cache: 'no-store' },
  )
}

export function listMemoryEvents(params: {
  reviewId?: number
  eventType?: MemoryEventType
  effective?: MemoryEventStatus
  page?: number
  pageSize?: number
} = {}): Promise<MemoryPage<MemoryEvent>> {
  const search = new URLSearchParams()
  if (params.reviewId) search.set('reviewId', String(params.reviewId))
  if (params.eventType) search.set('eventType', params.eventType)
  if (params.effective) search.set('effective', params.effective)
  if (params.page) search.set('page', String(params.page))
  if (params.pageSize) search.set('pageSize', String(params.pageSize))
  const query = search.toString()
  return adminFetch<MemoryPage<MemoryEvent>>(
    `/api/private/learning/memory/events${query ? `?${query}` : ''}`,
    { cache: 'no-store' },
  )
}

export function listMemoryCorrections(params: {
  reviewId?: number
  correctionType?: MemoryCorrectionType
  targetType?: MemoryCorrectionTargetType
  page?: number
  pageSize?: number
} = {}): Promise<MemoryPage<MemoryCorrection>> {
  const search = new URLSearchParams()
  if (params.reviewId) search.set('reviewId', String(params.reviewId))
  if (params.correctionType) search.set('correctionType', params.correctionType)
  if (params.targetType) search.set('targetType', params.targetType)
  if (params.page) search.set('page', String(params.page))
  if (params.pageSize) search.set('pageSize', String(params.pageSize))
  const query = search.toString()
  return adminFetch<MemoryPage<MemoryCorrection>>(
    `/api/private/learning/memory/corrections${query ? `?${query}` : ''}`,
    { cache: 'no-store' },
  )
}

export function createMemoryCorrection(
  payload: {
    correctionType: MemoryCorrectionType
    targetType: MemoryCorrectionTargetType
    targetKey: string
    mergeTargetFingerprint?: string | null
    reversalOfCorrectionEventId?: number | null
    reason: string
  },
  idempotencyKey: string,
): Promise<{
  correctionEventId: number
  ownerSequence: number
  correctionType: MemoryCorrectionType
  projectionVersion: number
  replayed: boolean
}> {
  return adminFetch<{
    correctionEventId: number
    ownerSequence: number
    correctionType: MemoryCorrectionType
    projectionVersion: number
    replayed: boolean
  }>('/api/private/learning/memory/corrections', {
    method: 'POST',
    headers: { 'Idempotency-Key': idempotencyKey },
    body: JSON.stringify(payload),
  })
}
