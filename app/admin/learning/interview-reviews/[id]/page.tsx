'use client'

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useParams, useRouter } from 'next/navigation'
import {
  Alert,
  Button,
  Card,
  Col,
  Divider,
  Empty,
  List,
  Result,
  Row,
  Space,
  Spin,
  Tag,
  Typography,
} from 'antd'
import {
  ArrowLeftOutlined,
  BulbOutlined,
  CheckOutlined,
  CloseOutlined,
  LinkOutlined,
  PlayCircleOutlined,
  ReloadOutlined,
} from '@ant-design/icons'

import { InterviewReportMarkdown } from '@/components/interview/InterviewReportMarkdown'

import {
  acceptInterviewReviewAction,
  analyzeInterviewReview,
  generateInterviewReferenceAnswer,
  getInterviewReview,
  rejectInterviewReviewAction,
  retryInterviewReview,
  type InterviewReferenceAnswerResponse,
  type InterviewReviewAction,
  type InterviewReviewCitation,
  type InterviewReviewDraft,
  type InterviewReviewFinding,
  type InterviewReviewQuestion,
} from '@/lib/api/private'
import { ApiError } from '@/lib/api/client'

const STATUS_LABELS: Record<string, string> = {
  draft: '草稿',
  parsing: '解析中',
  ready: '待分析',
  analyzing: '分析中',
  completed: '已完成',
  failed: '失败',
}

const STATUS_COLORS: Record<string, string> = {
  ready: 'blue',
  analyzing: 'processing',
  completed: 'green',
  failed: 'red',
}

const SOURCE_LABELS: Record<string, string> = {
  answer: '本次回答',
  resume: '本次简历',
  notion: 'Notion 证据',
  ai_general: 'AI 通用建议',
}

const FINDING_STATUS_LABELS: Record<string, string> = {
  candidate: '候选项',
  confirmed: '已确认待加强项',
  improving: '有所改善',
  recurred: '训练后再次出现',
  evidence_sufficient: '证据较充分',
}

const FINDING_STATUS_COLORS: Record<string, string> = {
  candidate: 'gold',
  confirmed: 'orange',
  improving: 'blue',
  recurred: 'red',
  evidence_sufficient: 'green',
}

const ACTION_TYPE_LABELS: Record<string, string> = {
  goal_update: '学习目标',
  plan_update: '学习计划',
}

const ACTION_STATUS_LABELS: Record<string, string> = {
  pending: '待确认',
  accepted: '已确认',
  rejected: '已拒绝',
  expired: '已过期',
}

const ACTION_STATUS_COLORS: Record<string, string> = {
  pending: 'gold',
  accepted: 'green',
  rejected: 'default',
  expired: 'default',
}

const SCORE_ANCHORS =
  '0 完全跑偏 · 3 有印象但理解有误 · 5 大方向对但浅 · 7 理解正确且有自己思考 · 10 深入透彻'

const QUESTION_TYPE_LABELS: Record<string, string> = {
  project_experience: '项目经历',
  internship_experience: '实习经历',
  general_technical: '普通八股',
  mixed: '混合问题',
}

const EVIDENCE_USAGE_LABELS: Record<string, string> = {
  used: '已使用个人证据',
  discarded: '已丢弃个人证据',
  not_applicable: '无个人证据可用',
}

function getErrorMessage(
  error: unknown,
  fallback = '加载复盘失败，请稍后重试'
) {
  if (error instanceof ApiError || error instanceof Error) return error.message
  return fallback
}

function formatDate(value?: string | null) {
  if (!value) return '-'
  return new Date(value).toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function getQuestionCitations(
  citations: InterviewReviewCitation[] | undefined,
  questionId?: number
) {
  if (!questionId) return []
  return (citations ?? []).filter(
    (citation) => citation.questionId === questionId
  )
}

function getCitationsByKeys(
  citations: InterviewReviewCitation[],
  keys?: string[]
) {
  if (!keys || keys.length === 0) return []
  const wanted = new Set(keys)
  return citations.filter((citation) => wanted.has(citation.sourceKey))
}

function SourceList({ citations }: { citations: InterviewReviewCitation[] }) {
  if (citations.length === 0) {
    return <Typography.Text type="secondary">暂无来源</Typography.Text>
  }

  return (
    <Space wrap size={[8, 8]}>
      {citations.map((citation) => {
        const label = SOURCE_LABELS[citation.sourceType] ?? citation.sourceType
        const content =
          citation.sourceType === 'notion' && citation.sourceUrl ? (
            <a href={citation.sourceUrl} target="_blank" rel="noreferrer">
              <LinkOutlined /> {citation.sourceTitle || label}
            </a>
          ) : (
            citation.sourceTitle || label
          )

        return (
          <Tag
            key={`${citation.id}-${citation.sourceKey}`}
            color={citation.sourceType === 'notion' ? 'cyan' : undefined}
          >
            {content}
          </Tag>
        )
      })}
    </Space>
  )
}

function InlineSources({
  citations,
}: {
  citations: InterviewReviewCitation[]
}) {
  return (
    <div>
      <Typography.Text strong>依据</Typography.Text>
      <div style={{ marginTop: 8 }}>
        <SourceList citations={citations} />
      </div>
    </div>
  )
}

function EvidenceStatus({ status }: { status?: string }) {
  if (status === 'supported') return <Tag color="green">有个人依据</Tag>
  if (status === 'conflict') return <Tag color="orange">存在待确认冲突</Tag>
  if (status === 'missing') return <Tag color="gold">缺少个人依据</Tag>
  return null
}

function EvidenceQuestions({
  questionIds,
  questions,
}: {
  questionIds: number[]
  questions: InterviewReviewQuestion[]
}) {
  if (questionIds.length === 0) {
    return <Typography.Text type="secondary">暂无关联题目</Typography.Text>
  }

  const questionById = new Map(
    questions.map((question, index) => [question.id, { question, index }])
  )
  return (
    <Space direction="vertical" size={4} className="w-full">
      {questionIds.map((questionId) => {
        const item = questionById.get(questionId)
        return (
          <Typography.Text key={questionId} className="whitespace-pre-wrap">
            {item
              ? `问题 ${item.index + 1}：${item.question.question}`
              : `问题 #${questionId}`}
          </Typography.Text>
        )
      })}
    </Space>
  )
}

function getRecord(value: unknown): Record<string, unknown> | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null
  return value as Record<string, unknown>
}

function getString(value: unknown) {
  return typeof value === 'string' && value.trim() ? value : null
}

function ActionPayloadPreview({ action }: { action: InterviewReviewAction }) {
  const payload = action.payload ?? {}
  const goal = getRecord(payload.goal)
  const plan = getRecord(payload.plan)
  const taskTitles = Array.isArray(payload.tasks)
    ? payload.tasks
        .map((task) => getString(getRecord(task)?.title))
        .filter((title): title is string => Boolean(title))
    : []
  const title =
    action.actionType === 'goal_update'
      ? getString(goal?.title)
      : getString(plan?.title)

  if (!title && taskTitles.length === 0) return null

  return (
    <div>
      <Typography.Text strong>
        {action.actionType === 'goal_update' ? '目标内容' : '计划内容'}
      </Typography.Text>
      {title && (
        <Typography.Paragraph className="!mb-1 !mt-1 whitespace-pre-wrap">
          {title}
        </Typography.Paragraph>
      )}
      {taskTitles.length > 0 && (
        <List
          size="small"
          className="!mt-1"
          dataSource={taskTitles}
          renderItem={(taskTitle) => <List.Item>{taskTitle}</List.Item>}
        />
      )}
    </div>
  )
}

function FindingItem({
  finding,
  questions,
  citations,
}: {
  finding: InterviewReviewFinding
  questions: InterviewReviewQuestion[]
  citations: InterviewReviewCitation[]
}) {
  return (
    <List.Item>
      <Space direction="vertical" size={8} className="w-full">
        <Space wrap>
          <Typography.Text strong>{finding.title}</Typography.Text>
          <Tag color={FINDING_STATUS_COLORS[finding.status]}>
            {FINDING_STATUS_LABELS[finding.status] ?? finding.status}
          </Tag>
        </Space>
        <Typography.Paragraph className="!mb-0 whitespace-pre-wrap">
          {finding.observation}
        </Typography.Paragraph>
        <div>
          <Typography.Text strong>证据题目</Typography.Text>
          <div className="mt-1">
            <EvidenceQuestions
              questionIds={finding.evidenceQuestionIds ?? []}
              questions={questions}
            />
          </div>
        </div>
        <div>
          <Typography.Text strong>证据引用</Typography.Text>
          <div className="mt-1">
            <SourceList
              citations={getCitationsByKeys(
                citations,
                finding.evidenceCitationKeys
              )}
            />
          </div>
        </div>
      </Space>
    </List.Item>
  )
}

export default function InterviewReviewDetailPage() {
  const params = useParams()
  const router = useRouter()
  const reviewId = Number(params.id)
  const [review, setReview] = useState<InterviewReviewDraft | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [referenceAnswers, setReferenceAnswers] = useState<
    Record<number, InterviewReferenceAnswerResponse>
  >({})
  const [referenceLoading, setReferenceLoading] = useState<
    Record<number, boolean>
  >({})
  const [referenceErrors, setReferenceErrors] = useState<
    Record<number, string>
  >({})
  const [analysisBusy, setAnalysisBusy] = useState(false)
  const [actionSubmittingId, setActionSubmittingId] = useState<number | null>(
    null
  )
  const [actionErrors, setActionErrors] = useState<Record<number, string>>({})
  const actionSubmittingRef = useRef<number | null>(null)

  const loadReview = useCallback(
    async (silent = false) => {
      if (!reviewId) return
      if (!silent) setLoading(true)
      setError('')
      try {
        setReview(await getInterviewReview(reviewId))
      } catch (err) {
        setError(getErrorMessage(err))
      } finally {
        if (!silent) setLoading(false)
      }
    },
    [reviewId]
  )

  useEffect(() => {
    void loadReview()
  }, [loadReview])

  useEffect(() => {
    if (!review || !['parsing', 'analyzing'].includes(review.status)) return

    let timer: number | undefined
    const refreshWhenVisible = () => {
      if (document.visibilityState !== 'visible') return
      window.clearInterval(timer)
      timer = window.setInterval(() => void loadReview(true), 2000)
    }

    refreshWhenVisible()
    document.addEventListener('visibilitychange', refreshWhenVisible)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', refreshWhenVisible)
    }
  }, [loadReview, review])

  const allCitations = review?.citations ?? []
  const report = review?.report ?? null
  const actions = review?.actions ?? []
  const pendingActionCount = actions.filter(
    (action) => action.status === 'pending'
  ).length
  const isAnalyzing =
    review?.status === 'parsing' || review?.status === 'analyzing'
  const canStartAnalysis =
    review?.status === 'ready' ||
    (review?.status === 'failed' && review.failureStage === 'analysis')

  const handleStartAnalysis = useCallback(async () => {
    if (!review || !canStartAnalysis) return
    const isRetry =
      review.status === 'failed' && review.failureStage === 'analysis'
    setAnalysisBusy(true)
    setError('')
    try {
      const result = isRetry
        ? await retryInterviewReview(review.id)
        : await analyzeInterviewReview(review.id)
      setReview((current) =>
        current
          ? {
              ...current,
              status: result.status,
              failureStage: null,
              failureMessage: null,
            }
          : current
      )
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setAnalysisBusy(false)
    }
  }, [canStartAnalysis, review])

  const handleReferenceAnswer = useCallback(
    async (question: InterviewReviewQuestion) => {
      if (
        !reviewId ||
        !question.id ||
        question.referenceAnswer ||
        referenceAnswers[question.id]
      )
        return
      setReferenceLoading((current) => ({
        ...current,
        [question.id as number]: true,
      }))
      setReferenceErrors((current) => ({
        ...current,
        [question.id as number]: '',
      }))
      try {
        const result = await generateInterviewReferenceAnswer(
          reviewId,
          question.id
        )
        setReferenceAnswers((current) => ({
          ...current,
          [question.id as number]: result,
        }))
        setReview((current) =>
          current
            ? {
                ...current,
                questions: current.questions.map((item) =>
                  item.id === question.id
                    ? {
                        ...item,
                        referenceAnswer: result.referenceAnswer,
                        referenceAnswerGeneratedAt: result.generatedAt,
                      }
                    : item
                ),
              }
            : current
        )
      } catch (err) {
        setReferenceErrors((current) => ({
          ...current,
          [question.id as number]: getErrorMessage(err),
        }))
      } finally {
        setReferenceLoading((current) => ({
          ...current,
          [question.id as number]: false,
        }))
      }
    },
    [referenceAnswers, reviewId]
  )

  const handleAcceptAction = useCallback(
    async (action: InterviewReviewAction) => {
      if (
        !reviewId ||
        action.status !== 'pending' ||
        actionSubmittingRef.current !== null
      )
        return
      actionSubmittingRef.current = action.id
      setActionSubmittingId(action.id)
      setActionErrors((current) => ({ ...current, [action.id]: '' }))
      try {
        await acceptInterviewReviewAction(reviewId, action.id)
        await loadReview(true)
      } catch (err) {
        setActionErrors((current) => ({
          ...current,
          [action.id]: getErrorMessage(err, '确认训练行动失败，请稍后重试'),
        }))
      } finally {
        actionSubmittingRef.current = null
        setActionSubmittingId(null)
      }
    },
    [loadReview, reviewId]
  )

  const handleRejectAction = useCallback(
    async (action: InterviewReviewAction) => {
      if (
        !reviewId ||
        action.status !== 'pending' ||
        actionSubmittingRef.current !== null
      )
        return
      actionSubmittingRef.current = action.id
      setActionSubmittingId(action.id)
      setActionErrors((current) => ({ ...current, [action.id]: '' }))
      try {
        await rejectInterviewReviewAction(reviewId, action.id)
        await loadReview(true)
      } catch (err) {
        setActionErrors((current) => ({
          ...current,
          [action.id]: getErrorMessage(err, '拒绝训练行动失败，请稍后重试'),
        }))
      } finally {
        actionSubmittingRef.current = null
        setActionSubmittingId(null)
      }
    },
    [loadReview, reviewId]
  )

  const metadata = useMemo(() => {
    if (!review) return []
    return [
      ['公司', review.company || '-'],
      ['岗位', review.position || '-'],
      ['轮次', review.interviewRound || '-'],
      ['面试日期', review.interviewDate || '-'],
      ['更新时间', formatDate(review.updatedAt)],
    ]
  }, [review])

  if (loading && !review) {
    return (
      <main className="min-h-screen bg-slate-50 p-6">
        <Card>
          <Spin tip="加载复盘中" />
        </Card>
      </main>
    )
  }

  if (!review && error) {
    return (
      <main className="min-h-screen bg-slate-50 p-6">
        <Result
          status="error"
          title="无法加载复盘"
          subTitle={error}
          extra={
            <Button onClick={() => void loadReview()} icon={<ReloadOutlined />}>
              重试
            </Button>
          }
        />
      </main>
    )
  }

  if (!review) return null

  return (
    <main className="min-h-screen bg-slate-50 px-4 py-6 sm:px-6 lg:px-8">
      <div className="mx-auto w-full max-w-[1440px]">
        <Space direction="vertical" size={24} className="w-full">
          <div className="rounded-2xl border border-slate-200 bg-white px-4 py-4 shadow-sm sm:px-5">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <Space direction="vertical" size={2}>
                <Button
                  type="link"
                  icon={<ArrowLeftOutlined />}
                  className="!px-0"
                  onClick={() =>
                    router.push('/admin/learning/interview-reviews')
                  }
                >
                  返回复盘列表
                </Button>
                <Typography.Title level={2} className="!mb-0">
                  {review.title}
                </Typography.Title>
                <Typography.Text type="secondary">
                  {review.company || '未填写公司'} ·{' '}
                  {review.position || '未填写岗位'}
                </Typography.Text>
              </Space>
              <Space wrap>
                <Tag color={STATUS_COLORS[review.status]}>
                  {STATUS_LABELS[review.status] ?? review.status}
                </Tag>
                {canStartAnalysis && (
                  <Button
                    type="primary"
                    icon={<PlayCircleOutlined />}
                    loading={analysisBusy}
                    onClick={() => void handleStartAnalysis()}
                  >
                    {review.status === 'failed' ? '重新分析' : '开始分析'}
                  </Button>
                )}
                <Button
                  icon={<ReloadOutlined />}
                  onClick={() => void loadReview()}
                  loading={loading}
                >
                  刷新
                </Button>
              </Space>
            </div>
          </div>

          {error && <Alert type="error" showIcon message={error} />}
          {isAnalyzing && (
            <Alert
              type="info"
              showIcon
              message="分析仍在进行，页面会自动更新状态。"
            />
          )}
          {review.status === 'failed' && (
            <Alert
              type="error"
              showIcon
              message={
                review.failureMessage || '复盘处理失败，请返回草稿页检查材料。'
              }
            />
          )}

          <Row gutter={[28, 28]} align="top">
            <Col xs={24} lg={16}>
              <Space direction="vertical" size={24} className="w-full">
                <Card title="复盘信息" className="shadow-sm">
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                    {metadata.map(([label, value]) => (
                      <div key={label}>
                        <Typography.Text type="secondary">
                          {label}
                        </Typography.Text>
                        <div>
                          <Typography.Text>{value}</Typography.Text>
                        </div>
                      </div>
                    ))}
                  </div>
                  {review.jdSummary && (
                    <>
                      <Divider />
                      <Typography.Text strong>岗位摘要</Typography.Text>
                      <Typography.Paragraph className="!mb-0 !mt-2 whitespace-pre-wrap">
                        {review.jdSummary}
                      </Typography.Paragraph>
                    </>
                  )}
                </Card>

                {report ? (
                  <>
                    <Card title="整体结论" className="shadow-sm">
                      <div className="grid gap-4 md:grid-cols-[minmax(148px,0.35fr)_1fr]">
                        <div className="flex flex-col items-center justify-center rounded-xl border border-blue-100 bg-blue-50 px-5 py-5 text-center">
                          <Typography.Text type="secondary">
                            本场平均分
                          </Typography.Text>
                          <div className="mt-1 text-4xl font-semibold tracking-tight text-blue-700">
                            {typeof report.averageScore === 'number'
                              ? report.averageScore.toFixed(1)
                              : '未评分'}
                            <span className="ml-1 text-base font-normal text-slate-500">
                              /10
                            </span>
                          </div>
                        </div>
                        <div className="rounded-xl border border-slate-200 bg-slate-50 px-5 py-4">
                          <Typography.Text strong>评分参考</Typography.Text>
                          <Typography.Paragraph
                            type="secondary"
                            className="!mb-0 !mt-2 !leading-7"
                          >
                            {SCORE_ANCHORS}
                          </Typography.Paragraph>
                        </div>
                      </div>
                      <div className="mt-5 rounded-xl border border-slate-200 bg-white px-5 py-4">
                        <Typography.Text strong>整体评价</Typography.Text>
                        <Typography.Paragraph className="!mb-0 !mt-2 whitespace-pre-wrap !leading-8">
                          {report.overallSummary || '暂无整体评价'}
                        </Typography.Paragraph>
                      </div>
                    </Card>

                    {report.reportMarkdown && (
                      <Card
                        className="shadow-sm"
                        title={<span>整场 Markdown 总结</span>}
                        extra={<Tag color="blue">阅读版</Tag>}
                      >
                        <InterviewReportMarkdown
                          content={report.reportMarkdown}
                          summaryOnly
                        />
                      </Card>
                    )}

                    <Card title="结构化观察" className="shadow-sm">
                      <Row gutter={[16, 16]}>
                        {(
                          [
                            ['表达习惯', report.expressionHabits],
                            ['思维优势', report.thinkingStrengths],
                            ['思维短板', report.thinkingWeaknesses],
                            ['历史进步', report.historicalProgress],
                            ['持续问题', report.persistentProblems],
                            ['新发现问题', report.newFindings],
                          ] as Array<[string, string[]]>
                        ).map(([label, values]) => (
                          <Col key={label} xs={24} md={12}>
                            <div className="h-full rounded-xl border border-slate-200 bg-slate-50/70 px-4 py-3">
                              <Typography.Text strong>{label}</Typography.Text>
                              <List
                                size="small"
                                className="review-insight-list !mt-2"
                                dataSource={values ?? []}
                                locale={{ emptyText: '暂无' }}
                                renderItem={(item) => (
                                  <List.Item>{item}</List.Item>
                                )}
                              />
                            </div>
                          </Col>
                        ))}
                      </Row>
                    </Card>

                    <Card title="亮点与风险" className="shadow-sm">
                      <Row gutter={[24, 24]}>
                        <Col xs={24} md={12}>
                          <Typography.Title level={5} className="!mb-3">
                            亮点
                          </Typography.Title>
                          <List
                            size="small"
                            dataSource={report.strengths ?? []}
                            locale={{ emptyText: '暂无亮点' }}
                            renderItem={(item) => (
                              <List.Item>
                                <Space
                                  direction="vertical"
                                  size={6}
                                  className="w-full"
                                >
                                  <Typography.Text strong>
                                    {item.title}
                                  </Typography.Text>
                                  <Typography.Text>
                                    {item.description}
                                  </Typography.Text>
                                  <SourceList
                                    citations={getCitationsByKeys(
                                      allCitations,
                                      item.citationKeys
                                    )}
                                  />
                                </Space>
                              </List.Item>
                            )}
                          />
                        </Col>
                        <Col xs={24} md={12}>
                          <Typography.Title level={5} className="!mb-3">
                            风险与缺口
                          </Typography.Title>
                          <List
                            size="small"
                            dataSource={report.risks ?? []}
                            locale={{ emptyText: '暂无风险记录' }}
                            renderItem={(item) => (
                              <List.Item>
                                <Space
                                  direction="vertical"
                                  size={6}
                                  className="w-full"
                                >
                                  <Typography.Text strong>
                                    {item.title}
                                  </Typography.Text>
                                  <Typography.Text>
                                    {item.description}
                                  </Typography.Text>
                                  <SourceList
                                    citations={getCitationsByKeys(
                                      allCitations,
                                      item.citationKeys
                                    )}
                                  />
                                </Space>
                              </List.Item>
                            )}
                          />
                        </Col>
                      </Row>
                    </Card>

                    <Card title="待加强项" className="shadow-sm">
                      <Typography.Paragraph type="secondary" className="!mb-3">
                        以下内容是基于本次回答的候选观察，不代表已经确认的能力结论。
                      </Typography.Paragraph>
                      <List
                        size="small"
                        dataSource={report.findings ?? []}
                        locale={{ emptyText: '暂无待加强项' }}
                        renderItem={(finding) => (
                          <FindingItem
                            finding={finding}
                            questions={review.questions}
                            citations={allCitations}
                          />
                        )}
                      />
                    </Card>
                  </>
                ) : (
                  <Card>
                    <Empty
                      description={isAnalyzing ? '报告生成中' : '暂无报告内容'}
                    />
                  </Card>
                )}

                <section
                  aria-labelledby="question-review-heading"
                  className="space-y-4"
                >
                  <div className="flex flex-wrap items-end justify-between gap-3">
                    <div>
                      <Typography.Title
                        id="question-review-heading"
                        level={4}
                        className="!mb-1"
                      >
                        逐题复盘
                      </Typography.Title>
                      <Typography.Text type="secondary">
                        按题查看原回答、评分依据、个人证据和改进建议。
                      </Typography.Text>
                    </div>
                    <Tag color="blue">{review.questions.length} 道题</Tag>
                  </div>
                  {review.questions.length === 0 ? (
                    <Card>
                      <Empty description="暂无问答" />
                    </Card>
                  ) : (
                    <Space direction="vertical" size={20} className="w-full">
                      {review.questions.map((question, index) => {
                        const questionCitations = getQuestionCitations(
                          allCitations,
                          question.id
                        )
                        const generated = question.id
                          ? referenceAnswers[question.id]
                          : undefined
                        const referenceAnswer =
                          generated?.referenceAnswer ?? question.referenceAnswer
                        const referenceCitations =
                          generated?.citations.map((citation) => ({
                            ...citation,
                            questionId: question.id ?? null,
                            scopeKey: `question:${question.id}:reference`,
                            sourceKey: `${citation.sourceType}:${citation.id}`,
                          })) ??
                          questionCitations.filter((citation) =>
                            citation.scopeKey.endsWith(':reference')
                          )
                        const analysis = question.analysis

                        return (
                          <Card
                            key={
                              question.id ?? `${question.sortOrder}-${index}`
                            }
                            className="shadow-sm"
                            title={
                              <div className="flex flex-wrap items-center gap-2">
                                <span>问题 {index + 1}</span>
                                {analysis && (
                                  <Tag color="blue">
                                    {typeof analysis.score === 'number'
                                      ? `${analysis.score.toFixed(1)} / 10`
                                      : '未评分'}
                                  </Tag>
                                )}
                              </div>
                            }
                          >
                            <Space
                              direction="vertical"
                              size={20}
                              className="w-full"
                            >
                              <div className="grid gap-4 md:grid-cols-2">
                                <div className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3">
                                  <Typography.Text type="secondary">
                                    问题
                                  </Typography.Text>
                                  <Typography.Paragraph className="!mb-0 !mt-2 whitespace-pre-wrap !leading-7">
                                    {question.question}
                                  </Typography.Paragraph>
                                </div>
                                <div className="rounded-xl border border-slate-200 bg-white px-4 py-3">
                                  <Typography.Text type="secondary">
                                    原回答
                                  </Typography.Text>
                                  <Typography.Paragraph className="!mb-0 !mt-2 whitespace-pre-wrap !leading-7">
                                    {question.answer}
                                  </Typography.Paragraph>
                                </div>
                              </div>
                              {analysis && (
                                <div className="border-t border-slate-200 pt-5">
                                  <div className="mb-4 flex flex-wrap items-center gap-2">
                                    <Typography.Text strong>
                                      分析结论
                                    </Typography.Text>
                                    <Tag>
                                      {QUESTION_TYPE_LABELS[
                                        analysis.questionType
                                      ] ?? analysis.questionType}
                                    </Tag>
                                    <Tag
                                      color={
                                        analysis.evidenceUsage === 'discarded'
                                          ? 'default'
                                          : analysis.evidenceUsage === 'used'
                                            ? 'green'
                                            : 'gold'
                                      }
                                    >
                                      {EVIDENCE_USAGE_LABELS[
                                        analysis.evidenceUsage
                                      ] ?? analysis.evidenceUsage}
                                    </Tag>
                                    <EvidenceStatus
                                      status={analysis.personalEvidenceStatus}
                                    />
                                  </div>
                                  <Space
                                    direction="vertical"
                                    size={14}
                                    className="w-full"
                                  >
                                    <div className="rounded-xl border border-blue-100 bg-blue-50/60 px-4 py-3">
                                      <Typography.Paragraph className="!mb-2 whitespace-pre-wrap !leading-7">
                                        <Typography.Text strong>
                                          评分理由：
                                        </Typography.Text>{' '}
                                        {analysis.scoreRationale}
                                      </Typography.Paragraph>
                                      <Typography.Paragraph className="!mb-2 whitespace-pre-wrap !leading-7">
                                        <Typography.Text strong>
                                          理解判断：
                                        </Typography.Text>{' '}
                                        {analysis.understanding}
                                      </Typography.Paragraph>
                                      <Typography.Paragraph className="!mb-0 whitespace-pre-wrap !leading-7">
                                        {analysis.summary}
                                      </Typography.Paragraph>
                                    </div>
                                    <div>
                                      <Typography.Text strong>
                                        回答证据
                                      </Typography.Text>
                                      <List
                                        size="small"
                                        className="!mt-1"
                                        dataSource={
                                          analysis.answerEvidence ?? []
                                        }
                                        locale={{ emptyText: '暂无' }}
                                        renderItem={(item) => (
                                          <List.Item className="whitespace-pre-wrap">
                                            {item}
                                          </List.Item>
                                        )}
                                      />
                                    </div>
                                    <Row gutter={[12, 12]}>
                                      <Col xs={24} md={8}>
                                        <div className="h-full rounded-xl border border-emerald-100 bg-emerald-50/50 px-3 py-3">
                                          <Typography.Text strong>
                                            优点
                                          </Typography.Text>
                                          <List
                                            size="small"
                                            className="!mt-1"
                                            dataSource={
                                              analysis.strengths ?? []
                                            }
                                            locale={{ emptyText: '暂无' }}
                                            renderItem={(item) => (
                                              <List.Item>{item}</List.Item>
                                            )}
                                          />
                                        </div>
                                      </Col>
                                      <Col xs={24} md={8}>
                                        <div className="h-full rounded-xl border border-rose-100 bg-rose-50/50 px-3 py-3">
                                          <Typography.Text strong>
                                            缺点
                                          </Typography.Text>
                                          <List
                                            size="small"
                                            className="!mt-1"
                                            dataSource={
                                              analysis.weaknesses ?? []
                                            }
                                            locale={{ emptyText: '暂无' }}
                                            renderItem={(item) => (
                                              <List.Item>{item}</List.Item>
                                            )}
                                          />
                                        </div>
                                      </Col>
                                      <Col xs={24} md={8}>
                                        <div className="h-full rounded-xl border border-amber-100 bg-amber-50/50 px-3 py-3">
                                          <Typography.Text strong>
                                            改进建议
                                          </Typography.Text>
                                          <List
                                            size="small"
                                            className="!mt-1"
                                            dataSource={
                                              analysis.improvementAdvice ?? []
                                            }
                                            locale={{ emptyText: '暂无' }}
                                            renderItem={(item) => (
                                              <List.Item>{item}</List.Item>
                                            )}
                                          />
                                        </div>
                                      </Col>
                                    </Row>
                                    <div>
                                      <Typography.Text strong>
                                        遗漏关键点
                                      </Typography.Text>
                                      <Space wrap className="mt-2">
                                        {(analysis.missingKeyPoints ?? []).map(
                                          (item) => (
                                            <Tag key={item}>{item}</Tag>
                                          )
                                        )}
                                      </Space>
                                    </div>
                                    {analysis.findings.length > 0 && (
                                      <List
                                        size="small"
                                        dataSource={analysis.findings}
                                        renderItem={(item) => (
                                          <List.Item>{item}</List.Item>
                                        )}
                                      />
                                    )}
                                    <div>
                                      <Typography.Text strong>
                                        改进框架
                                      </Typography.Text>
                                      <List
                                        size="small"
                                        className="!mt-1"
                                        dataSource={
                                          analysis.improvementFramework
                                        }
                                        renderItem={(item) => (
                                          <List.Item>{item}</List.Item>
                                        )}
                                      />
                                    </div>
                                    <div>
                                      <Typography.Text strong>
                                        关键知识点
                                      </Typography.Text>
                                      <Space wrap className="mt-2">
                                        {analysis.keyPoints.map((item) => (
                                          <Tag key={item}>{item}</Tag>
                                        ))}
                                      </Space>
                                    </div>
                                  </Space>
                                </div>
                              )}
                              <InlineSources
                                citations={questionCitations.filter(
                                  (citation) =>
                                    !citation.scopeKey.endsWith(':reference')
                                )}
                              />
                              {analysis?.personalEvidenceStatus ===
                                'missing' && (
                                <Alert
                                  type="warning"
                                  showIcon
                                  message="当前没有足够的个人材料依据；参考答案中的个人经历需要你补充确认。"
                                />
                              )}
                              <div className="border-t border-slate-200 pt-5">
                                {referenceAnswer ? (
                                  <Space
                                    direction="vertical"
                                    size={8}
                                    className="w-full rounded-xl border border-amber-200 bg-amber-50/60 px-4 py-4"
                                  >
                                    <Space>
                                      <BulbOutlined />
                                      <Typography.Text strong>
                                        参考答案
                                      </Typography.Text>
                                      <Tag color="green">已生成</Tag>
                                    </Space>
                                    <Typography.Paragraph className="!mb-0 whitespace-pre-wrap !leading-7">
                                      {referenceAnswer}
                                    </Typography.Paragraph>
                                    <InlineSources
                                      citations={referenceCitations}
                                    />
                                  </Space>
                                ) : (
                                  <Space direction="vertical" size={8}>
                                    <Typography.Text strong>
                                      参考答案
                                    </Typography.Text>
                                    <Button
                                      icon={<BulbOutlined />}
                                      loading={
                                        question.id
                                          ? referenceLoading[question.id]
                                          : false
                                      }
                                      disabled={
                                        !question.id ||
                                        !review.report ||
                                        review.status !== 'completed'
                                      }
                                      onClick={() =>
                                        void handleReferenceAnswer(question)
                                      }
                                    >
                                      生成参考答案
                                    </Button>
                                    {question.id &&
                                      referenceErrors[question.id] && (
                                        <Alert
                                          type="error"
                                          showIcon
                                          message={referenceErrors[question.id]}
                                        />
                                      )}
                                  </Space>
                                )}
                              </div>
                            </Space>
                          </Card>
                        )
                      })}
                    </Space>
                  )}
                </section>
              </Space>
            </Col>

            <Col xs={24} lg={8}>
              <div className="lg:sticky lg:top-6">
                <Card
                  className="shadow-sm"
                  title={
                    <Space>
                      <BulbOutlined />
                      训练行动
                    </Space>
                  }
                  extra={
                    pendingActionCount > 0 ? (
                      <Tag color="gold">{pendingActionCount} 项待确认</Tag>
                    ) : null
                  }
                >
                  {actions.length === 0 ? (
                    <Empty
                      image={Empty.PRESENTED_IMAGE_SIMPLE}
                      description="暂无训练行动"
                    />
                  ) : (
                    <Space direction="vertical" size={12} className="w-full">
                      {actions.map((action) => {
                        const submitting = actionSubmittingId === action.id
                        const actionEvidence = action.evidence ?? {}
                        const evidenceQuestionIds =
                          actionEvidence.questionIds ?? []
                        const evidenceCitationKeys =
                          actionEvidence.citationKeys ?? []

                        return (
                          <div
                            key={action.id}
                            className="rounded-xl border border-l-4 border-slate-200 border-l-blue-400 bg-slate-50 p-4"
                          >
                            <Space
                              direction="vertical"
                              size={10}
                              className="w-full"
                            >
                              <Space wrap>
                                <Tag
                                  color={
                                    action.status === 'pending'
                                      ? 'blue'
                                      : undefined
                                  }
                                >
                                  {ACTION_TYPE_LABELS[action.actionType] ??
                                    action.actionType}
                                </Tag>
                                <Tag
                                  color={ACTION_STATUS_COLORS[action.status]}
                                >
                                  {ACTION_STATUS_LABELS[action.status] ??
                                    action.status}
                                </Tag>
                              </Space>
                              <Typography.Text strong>
                                {action.title}
                              </Typography.Text>
                              {action.description && (
                                <Typography.Paragraph className="!mb-0 whitespace-pre-wrap !leading-7">
                                  {action.description}
                                </Typography.Paragraph>
                              )}
                              {action.reason && (
                                <Alert
                                  type="info"
                                  showIcon
                                  message="生成依据"
                                  description={action.reason}
                                />
                              )}
                              <ActionPayloadPreview action={action} />
                              {evidenceQuestionIds.length > 0 && (
                                <div>
                                  <Typography.Text strong>
                                    关联题目
                                  </Typography.Text>
                                  <div className="mt-1">
                                    <EvidenceQuestions
                                      questionIds={evidenceQuestionIds}
                                      questions={review.questions}
                                    />
                                  </div>
                                </div>
                              )}
                              {evidenceCitationKeys.length > 0 && (
                                <div>
                                  <Typography.Text strong>
                                    关联引用
                                  </Typography.Text>
                                  <div className="mt-1">
                                    <SourceList
                                      citations={getCitationsByKeys(
                                        allCitations,
                                        evidenceCitationKeys
                                      )}
                                    />
                                  </div>
                                </div>
                              )}
                              {actionErrors[action.id] && (
                                <Alert
                                  type="error"
                                  showIcon
                                  message={actionErrors[action.id]}
                                />
                              )}
                              {action.status === 'pending' && (
                                <Space wrap>
                                  <Button
                                    type="primary"
                                    icon={<CheckOutlined />}
                                    loading={submitting}
                                    disabled={actionSubmittingId !== null}
                                    onClick={() =>
                                      void handleAcceptAction(action)
                                    }
                                  >
                                    确认
                                  </Button>
                                  <Button
                                    danger
                                    icon={<CloseOutlined />}
                                    loading={submitting}
                                    disabled={actionSubmittingId !== null}
                                    onClick={() =>
                                      void handleRejectAction(action)
                                    }
                                  >
                                    拒绝
                                  </Button>
                                </Space>
                              )}
                            </Space>
                          </div>
                        )
                      })}
                    </Space>
                  )}
                </Card>
              </div>
            </Col>
          </Row>
        </Space>
      </div>
    </main>
  )
}
