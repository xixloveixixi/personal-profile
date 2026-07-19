'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'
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
  LinkOutlined,
  PlayCircleOutlined,
  ReloadOutlined,
} from '@ant-design/icons'

import {
  analyzeInterviewReview,
  generateInterviewReferenceAnswer,
  getInterviewReview,
  retryInterviewReview,
  type InterviewReferenceAnswerResponse,
  type InterviewReviewCitation,
  type InterviewReviewDraft,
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

function getErrorMessage(error: unknown) {
  if (error instanceof ApiError || error instanceof Error) return error.message
  return '加载复盘失败，请稍后重试'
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

function getQuestionCitations(citations: InterviewReviewCitation[] | undefined, questionId?: number) {
  if (!questionId) return []
  return (citations ?? []).filter((citation) => citation.questionId === questionId)
}

function getCitationsByKeys(citations: InterviewReviewCitation[], keys?: string[]) {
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
        const content = citation.sourceType === 'notion' && citation.sourceUrl ? (
          <a href={citation.sourceUrl} target="_blank" rel="noreferrer">
            <LinkOutlined /> {citation.sourceTitle || label}
          </a>
        ) : (
          citation.sourceTitle || label
        )

        return (
          <Tag key={`${citation.id}-${citation.sourceKey}`} color={citation.sourceType === 'notion' ? 'cyan' : undefined}>
            {content}
          </Tag>
        )
      })}
    </Space>
  )
}

function InlineSources({ citations }: { citations: InterviewReviewCitation[] }) {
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

export default function InterviewReviewDetailPage() {
  const params = useParams()
  const router = useRouter()
  const reviewId = Number(params.id)
  const [review, setReview] = useState<InterviewReviewDraft | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [referenceAnswers, setReferenceAnswers] = useState<Record<number, InterviewReferenceAnswerResponse>>({})
  const [referenceLoading, setReferenceLoading] = useState<Record<number, boolean>>({})
  const [referenceErrors, setReferenceErrors] = useState<Record<number, string>>({})
  const [analysisBusy, setAnalysisBusy] = useState(false)

  const loadReview = useCallback(async (silent = false) => {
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
  }, [reviewId])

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
  const pendingActionCount = report?.actionSuggestionIds?.length ?? 0
  const isAnalyzing = review?.status === 'parsing' || review?.status === 'analyzing'
  const canStartAnalysis = review?.status === 'ready'
    || (review?.status === 'failed' && review.failureStage === 'analysis')

  const handleStartAnalysis = useCallback(async () => {
    if (!review || !canStartAnalysis) return
    const isRetry = review.status === 'failed' && review.failureStage === 'analysis'
    setAnalysisBusy(true)
    setError('')
    try {
      const result = isRetry
        ? await retryInterviewReview(review.id)
        : await analyzeInterviewReview(review.id)
      setReview((current) => current ? {
        ...current,
        status: result.status,
        failureStage: null,
        failureMessage: null,
      } : current)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setAnalysisBusy(false)
    }
  }, [canStartAnalysis, review])

  const handleReferenceAnswer = useCallback(async (question: InterviewReviewQuestion) => {
    if (!reviewId || !question.id || question.referenceAnswer || referenceAnswers[question.id]) return
    setReferenceLoading((current) => ({ ...current, [question.id as number]: true }))
    setReferenceErrors((current) => ({ ...current, [question.id as number]: '' }))
    try {
      const result = await generateInterviewReferenceAnswer(reviewId, question.id)
      setReferenceAnswers((current) => ({ ...current, [question.id as number]: result }))
      setReview((current) => current ? {
        ...current,
        questions: current.questions.map((item) => item.id === question.id ? {
          ...item,
          referenceAnswer: result.referenceAnswer,
          referenceAnswerGeneratedAt: result.generatedAt,
        } : item),
      } : current)
    } catch (err) {
      setReferenceErrors((current) => ({
        ...current,
        [question.id as number]: getErrorMessage(err),
      }))
    } finally {
      setReferenceLoading((current) => ({ ...current, [question.id as number]: false }))
    }
  }, [referenceAnswers, reviewId])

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
    return <main className="min-h-screen bg-slate-50 p-6"><Card><Spin tip="加载复盘中" /></Card></main>
  }

  if (!review && error) {
    return (
      <main className="min-h-screen bg-slate-50 p-6">
        <Result status="error" title="无法加载复盘" subTitle={error} extra={<Button onClick={() => void loadReview()} icon={<ReloadOutlined />}>重试</Button>} />
      </main>
    )
  }

  if (!review) return null

  return (
    <main className="min-h-screen bg-slate-50 p-6">
      <Space direction="vertical" size={20} className="w-full">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Space direction="vertical" size={2}>
            <Button type="link" icon={<ArrowLeftOutlined />} className="!px-0" onClick={() => router.push('/admin/learning/interview-reviews')}>
              返回复盘列表
            </Button>
            <Typography.Title level={2} className="!mb-0">{review.title}</Typography.Title>
            <Typography.Text type="secondary">{review.company || '未填写公司'} · {review.position || '未填写岗位'}</Typography.Text>
          </Space>
          <Space>
            <Tag color={STATUS_COLORS[review.status]}>{STATUS_LABELS[review.status] ?? review.status}</Tag>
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
            <Button icon={<ReloadOutlined />} onClick={() => void loadReview()} loading={loading}>刷新</Button>
          </Space>
        </div>

        {error && <Alert type="error" showIcon message={error} />}
        {isAnalyzing && <Alert type="info" showIcon message="分析仍在进行，页面会自动更新状态。" />}
        {review.status === 'failed' && <Alert type="error" showIcon message={review.failureMessage || '复盘处理失败，请返回草稿页检查材料。'} />}

        <Row gutter={[24, 24]} align="top">
          <Col xs={24} lg={16}>
            <Space direction="vertical" size={20} className="w-full">
              <Card title="复盘信息">
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  {metadata.map(([label, value]) => (
                    <div key={label}>
                      <Typography.Text type="secondary">{label}</Typography.Text>
                      <div><Typography.Text>{value}</Typography.Text></div>
                    </div>
                  ))}
                </div>
                {review.jdSummary && <><Divider /><Typography.Text strong>岗位摘要</Typography.Text><Typography.Paragraph className="!mb-0 !mt-2 whitespace-pre-wrap">{review.jdSummary}</Typography.Paragraph></>}
              </Card>

              {report ? (
                <Card title="整体结论">
                  <Typography.Paragraph className="whitespace-pre-wrap">{report.overallSummary}</Typography.Paragraph>
                  <Row gutter={[16, 16]}>
                    <Col xs={24} md={12}>
                      <Typography.Title level={5}>亮点</Typography.Title>
                      <List
                        size="small"
                        dataSource={report.strengths ?? []}
                        locale={{ emptyText: '暂无亮点' }}
                        renderItem={(item) => <List.Item><Space direction="vertical" size={6}><Typography.Text strong>{item.title}</Typography.Text><Typography.Text>{item.description}</Typography.Text><SourceList citations={getCitationsByKeys(allCitations, item.citationKeys)} /></Space></List.Item>}
                      />
                    </Col>
                    <Col xs={24} md={12}>
                      <Typography.Title level={5}>风险与缺口</Typography.Title>
                      <List
                        size="small"
                        dataSource={report.risks ?? []}
                        locale={{ emptyText: '暂无风险记录' }}
                        renderItem={(item) => <List.Item><Space direction="vertical" size={6}><Typography.Text strong>{item.title}</Typography.Text><Typography.Text>{item.description}</Typography.Text><SourceList citations={getCitationsByKeys(allCitations, item.citationKeys)} /></Space></List.Item>}
                      />
                    </Col>
                  </Row>
                </Card>
              ) : (
                <Card><Empty description={isAnalyzing ? '报告生成中' : '暂无报告内容'} /></Card>
              )}

              <div>
                <Typography.Title level={4}>逐题复盘</Typography.Title>
                {review.questions.length === 0 ? <Card><Empty description="暂无问答" /></Card> : (
                  <Space direction="vertical" size={16} className="w-full">
                    {review.questions.map((question, index) => {
                      const questionCitations = getQuestionCitations(allCitations, question.id)
                      const generated = question.id ? referenceAnswers[question.id] : undefined
                      const referenceAnswer = generated?.referenceAnswer ?? question.referenceAnswer
                      const referenceCitations = generated?.citations.map((citation) => ({
                        ...citation,
                        questionId: question.id ?? null,
                        scopeKey: `question:${question.id}:reference`,
                        sourceKey: `${citation.sourceType}:${citation.id}`,
                      })) ?? questionCitations.filter((citation) => citation.scopeKey.endsWith(':reference'))
                      const analysis = question.analysis

                      return (
                        <Card key={question.id ?? `${question.sortOrder}-${index}`} size="small" title={`问题 ${index + 1}`}>
                          <Space direction="vertical" size={14} className="w-full">
                            <div><Typography.Text strong>问题</Typography.Text><Typography.Paragraph className="!mb-0 !mt-1 whitespace-pre-wrap">{question.question}</Typography.Paragraph></div>
                            <div><Typography.Text strong>原回答</Typography.Text><Typography.Paragraph className="!mb-0 !mt-1 whitespace-pre-wrap">{question.answer}</Typography.Paragraph></div>
                            {analysis && (
                              <>
                                <Divider className="!my-1" />
                                <Space direction="vertical" size={10} className="w-full">
                                  <Space wrap><Typography.Text strong>分析</Typography.Text><EvidenceStatus status={analysis.personalEvidenceStatus} /></Space>
                                  <Typography.Paragraph className="!mb-0 whitespace-pre-wrap">{analysis.summary}</Typography.Paragraph>
                                  {analysis.findings.length > 0 && <List size="small" dataSource={analysis.findings} renderItem={(item) => <List.Item>{item}</List.Item>} />}
                                  <div><Typography.Text strong>改进框架</Typography.Text><List size="small" dataSource={analysis.improvementFramework} renderItem={(item) => <List.Item>{item}</List.Item>} /></div>
                                  <div><Typography.Text strong>关键知识点</Typography.Text><Space wrap>{analysis.keyPoints.map((item) => <Tag key={item}>{item}</Tag>)}</Space></div>
                                </Space>
                              </>
                            )}
                            <InlineSources citations={questionCitations.filter((citation) => !citation.scopeKey.endsWith(':reference'))} />
                            {analysis?.personalEvidenceStatus === 'missing' && <Alert type="warning" showIcon message="当前没有足够的个人材料依据；参考答案中的个人经历需要你补充确认。" />}
                            <Divider className="!my-1" />
                            {referenceAnswer ? (
                              <Space direction="vertical" size={8} className="w-full">
                                <Space><BulbOutlined /><Typography.Text strong>参考答案</Typography.Text><Tag color="green">已生成</Tag></Space>
                                <Typography.Paragraph className="!mb-0 whitespace-pre-wrap">{referenceAnswer}</Typography.Paragraph>
                                <InlineSources citations={referenceCitations} />
                              </Space>
                            ) : (
                              <Space direction="vertical" size={8}>
                                <Button
                                  icon={<BulbOutlined />}
                                  loading={question.id ? referenceLoading[question.id] : false}
                                  disabled={!question.id || !review.report || review.status !== 'completed'}
                                  onClick={() => void handleReferenceAnswer(question)}
                                >
                                  生成参考答案
                                </Button>
                                {question.id && referenceErrors[question.id] && <Alert type="error" showIcon message={referenceErrors[question.id]} />}
                              </Space>
                            )}
                          </Space>
                        </Card>
                      )
                    })}
                  </Space>
                )}
              </div>
            </Space>
          </Col>

          <Col xs={24} lg={8}>
            <Card title={<Space><BulbOutlined />行动建议</Space>}>
              {pendingActionCount > 0 ? (
                <Alert type="info" showIcon message={`报告关联 ${pendingActionCount} 项行动建议`} description="建议确认卡片将在学习闭环联动完成后显示。" />
              ) : (
                <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无待确认行动" />
              )}
            </Card>
          </Col>
        </Row>
      </Space>
    </main>
  )
}
