'use client'

import { useEffect, useState } from 'react'
import { Alert, Button, Card, Divider, Input, Space, Tag, Typography, message } from 'antd'
import { ArrowDownOutlined, ArrowUpOutlined, DeleteOutlined, PlusOutlined, SaveOutlined, UploadOutlined } from '@ant-design/icons'

import {
  createInterviewReview,
  getInterviewReview,
  parseInterviewReviewMaterials,
  updateInterviewReviewDraft,
  type InterviewResumeSummary,
  type InterviewReviewQuestion,
} from '@/lib/api/private'
import { ApiError } from '@/lib/api/client'

const EMPTY_RESUME_SUMMARY: InterviewResumeSummary = {
  skills: [],
  experiences: [],
  projects: [],
}

function normalizeQuestions(questions: InterviewReviewQuestion[]) {
  return questions.map((item, index) => ({
    ...item,
    sortOrder: index + 1,
    question: item.question ?? '',
    answer: item.answer ?? '',
  }))
}

export default function NewInterviewReviewPage({
  searchParams,
}: {
  searchParams?: { reviewId?: string }
}) {
  const [title, setTitle] = useState('')
  const [company, setCompany] = useState('')
  const [position, setPosition] = useState('')
  const [interviewRound, setInterviewRound] = useState('')
  const [interviewDate, setInterviewDate] = useState('')
  const [jdText, setJdText] = useState('')
  const [jdSummary, setJdSummary] = useState<string | null>(null)
  const [resumeSummary, setResumeSummary] = useState<InterviewResumeSummary | null>(null)
  const [qaDocument, setQaDocument] = useState<File | null>(null)
  const [resumeDocument, setResumeDocument] = useState<File | null>(null)
  const [reviewId, setReviewId] = useState<number | null>(null)
  const [questions, setQuestions] = useState<InterviewReviewQuestion[]>([])
  const [status, setStatus] = useState('draft')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [messageApi, contextHolder] = message.useMessage()

  const existingReviewId = Number(searchParams?.reviewId ?? 0)

  useEffect(() => {
    if (!existingReviewId) return
    setBusy(true)
    void getInterviewReview(existingReviewId)
      .then((review) => {
        setReviewId(review.id)
        setTitle(review.title)
        setCompany(review.company)
        setPosition(review.position)
        setInterviewRound(review.interviewRound)
        setInterviewDate(review.interviewDate ?? '')
        setJdSummary(review.jdSummary)
        setResumeSummary(review.resumeSummary)
        setQuestions(normalizeQuestions(review.questions))
        setStatus(review.status)
      })
      .catch((err: unknown) => {
        setError(err instanceof ApiError ? err.message : '加载复盘失败')
      })
      .finally(() => setBusy(false))
  }, [existingReviewId])

  const ensureReview = async () => {
    if (reviewId) return reviewId
    if (!title.trim()) throw new Error('请填写复盘标题')
    const created = await createInterviewReview({
      title: title.trim(),
      company: company.trim(),
      position: position.trim(),
      interviewRound: interviewRound.trim(),
      interviewDate: interviewDate || null,
    })
    setReviewId(created.id)
    setStatus(created.status)
    return created.id
  }

  const parseMaterials = async () => {
    if (!qaDocument) {
      setError('请先选择问答文档')
      return
    }
    setBusy(true)
    setError('')
    try {
      const id = await ensureReview()
      const parsed = await parseInterviewReviewMaterials(id, qaDocument, resumeDocument ?? undefined, jdText)
      setQuestions(normalizeQuestions(parsed.questions))
      setJdSummary(parsed.jdSummary)
      setResumeSummary(parsed.resumeSummary)
      setStatus(parsed.status)
      messageApi.success('材料解析完成，请校正问答后保存')
    } catch (err) {
      setError(err instanceof ApiError || err instanceof Error ? err.message : '材料解析失败')
    } finally {
      setBusy(false)
    }
  }

  const updateQuestion = (index: number, field: 'question' | 'answer', value: string) => {
    setQuestions((current) => current.map((item, itemIndex) => (
      itemIndex === index ? { ...item, [field]: value } : item
    )))
  }

  const moveQuestion = (index: number, offset: -1 | 1) => {
    setQuestions((current) => {
      const nextIndex = index + offset
      if (nextIndex < 0 || nextIndex >= current.length) return current
      const next = [...current]
      const [item] = next.splice(index, 1)
      next.splice(nextIndex, 0, item)
      return normalizeQuestions(next)
    })
  }

  const removeQuestion = (index: number) => {
    setQuestions((current) => normalizeQuestions(current.filter((_, itemIndex) => itemIndex !== index)))
  }

  const addQuestion = () => {
    setQuestions((current) => normalizeQuestions([
      ...current,
      { sortOrder: current.length + 1, question: '', answer: '' },
    ]))
  }

  const saveDraft = async () => {
    if (!reviewId) {
      setError('请先上传并解析问答文档')
      return
    }
    const normalized = normalizeQuestions(questions)
    if (!normalized.some((item) => item.question.trim() && item.answer.trim())) {
      setError('至少保留一组完整的问题和回答')
      return
    }
    if (normalized.some((item) => !item.question.trim() || !item.answer.trim())) {
      setError('请补全或删除空的问题和回答')
      return
    }
    setBusy(true)
    setError('')
    try {
      const saved = await updateInterviewReviewDraft(reviewId, {
        title: title.trim(),
        company: company.trim(),
        position: position.trim(),
        interviewRound: interviewRound.trim(),
        interviewDate: interviewDate || null,
        jdSummary: jdSummary || null,
        resumeSummary: resumeSummary || EMPTY_RESUME_SUMMARY,
        questions: normalized,
      })
      setQuestions(normalizeQuestions(saved.questions))
      setStatus(saved.status)
      messageApi.success('复盘草稿已保存')
    } catch (err) {
      setError(err instanceof ApiError || err instanceof Error ? err.message : '保存失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="min-h-screen bg-slate-50 p-6">
      {contextHolder}
      <Space direction="vertical" size={16} className="w-full">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <Typography.Title level={3} className="!mb-1">新建面试复盘</Typography.Title>
            <Typography.Text type="secondary">先解析材料，再校正问答并保存草稿</Typography.Text>
          </div>
          <Space>
            {reviewId && <Tag color={status === 'ready' ? 'blue' : 'default'}>#{reviewId} · {status}</Tag>}
            <Button type="primary" icon={<SaveOutlined />} loading={busy} onClick={() => void saveDraft()}>保存草稿</Button>
          </Space>
        </div>

        {error && <Alert type="error" showIcon message={error} />}

        <Card title="复盘信息">
          <div className="grid gap-4 md:grid-cols-2">
            <Input addonBefore="标题" value={title} onChange={(event) => setTitle(event.target.value)} maxLength={128} />
            <Input addonBefore="公司" value={company} onChange={(event) => setCompany(event.target.value)} maxLength={128} />
            <Input addonBefore="岗位" value={position} onChange={(event) => setPosition(event.target.value)} maxLength={128} />
            <Input addonBefore="轮次" value={interviewRound} onChange={(event) => setInterviewRound(event.target.value)} maxLength={64} />
            <label className="flex items-center gap-2 text-sm text-slate-600">
              <span>日期</span>
              <input className="h-8 rounded border border-slate-300 px-2" type="date" value={interviewDate} onChange={(event) => setInterviewDate(event.target.value)} />
            </label>
          </div>
          <Divider />
          <Input.TextArea
            value={jdText}
            onChange={(event) => setJdText(event.target.value)}
            maxLength={50000}
            rows={4}
            placeholder="可选 JD 文本"
          />
        </Card>

        <Card title="上传材料">
          <div className="grid gap-4 md:grid-cols-2">
            <label className="flex flex-col gap-2 text-sm text-slate-600">
              <span>问答文档（必填）</span>
              <input type="file" accept=".docx,.md,.txt,.pdf" onChange={(event) => setQaDocument(event.target.files?.[0] ?? null)} />
            </label>
            <label className="flex flex-col gap-2 text-sm text-slate-600">
              <span>简历文档（可选）</span>
              <input type="file" accept=".docx,.md,.txt,.pdf" onChange={(event) => setResumeDocument(event.target.files?.[0] ?? null)} />
            </label>
          </div>
          <Button className="mt-4" icon={<UploadOutlined />} loading={busy} onClick={() => void parseMaterials()}>上传并解析</Button>
          {jdSummary && <Typography.Paragraph className="!mb-0 !mt-4 whitespace-pre-wrap">JD 摘要：{jdSummary}</Typography.Paragraph>}
        </Card>

        <Card
          title={`问答校正（${questions.length}）`}
          extra={<Button icon={<PlusOutlined />} onClick={addQuestion}>新增问题</Button>}
        >
          {questions.length === 0 ? (
            <Typography.Text type="secondary">解析后将在这里显示问答</Typography.Text>
          ) : (
            <Space direction="vertical" size={12} className="w-full">
              {questions.map((item, index) => (
                <Card key={`${item.id ?? 'new'}-${index}`} size="small" title={`问题 ${index + 1}`}>
                  <Space direction="vertical" size={8} className="w-full">
                    <Input.TextArea value={item.question} onChange={(event) => updateQuestion(index, 'question', event.target.value)} rows={2} placeholder="问题" />
                    <Input.TextArea value={item.answer} onChange={(event) => updateQuestion(index, 'answer', event.target.value)} rows={4} placeholder="回答" />
                    <Space>
                      <Button size="small" icon={<ArrowUpOutlined />} disabled={index === 0} onClick={() => moveQuestion(index, -1)} aria-label="上移问题" />
                      <Button size="small" icon={<ArrowDownOutlined />} disabled={index === questions.length - 1} onClick={() => moveQuestion(index, 1)} aria-label="下移问题" />
                      <Button size="small" danger icon={<DeleteOutlined />} onClick={() => removeQuestion(index)}>删除</Button>
                    </Space>
                  </Space>
                </Card>
              ))}
            </Space>
          )}
        </Card>
      </Space>
    </main>
  )
}
