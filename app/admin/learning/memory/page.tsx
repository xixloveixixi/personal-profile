'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Drawer,
  Empty,
  Input,
  Modal,
  Pagination,
  Progress,
  Row,
  Select,
  Space,
  Table,
  Tabs,
  Tag,
  Timeline,
  Tooltip,
  Typography,
  message,
} from 'antd'
import {
  EyeOutlined,
  FolderOpenOutlined,
  HistoryOutlined,
  MergeCellsOutlined,
  ReloadOutlined,
  RollbackOutlined,
  WarningOutlined,
} from '@ant-design/icons'
import type { ColumnsType } from 'antd/es/table'

import { ApiError } from '@/lib/api/client'
import {
  createMemoryCorrection,
  getMemoryProfile,
  listMemoryCorrections,
  listMemoryEvents,
  type MemoryCorrection,
  type MemoryCorrectionType,
  type MemoryEvent,
  type MemoryFinding,
  type MemoryFindingStatus,
  type MemoryProfileResponse,
  type MemorySubjectType,
  type MemoryTopic,
} from '@/lib/api/private'

const PAGE_SIZE = 20

const FINDING_STATUS_LABELS: Record<string, string> = {
  active: '活跃',
  improved: '已改善',
  regressed: '复发',
  archived: '已归档',
  invalid: '已标记错误',
  merged: '已合并',
}

const FINDING_STATUS_COLORS: Record<string, string> = {
  active: 'orange',
  improved: 'green',
  regressed: 'red',
  archived: 'default',
  invalid: 'red',
  merged: 'purple',
}

const TREND_LABELS: Record<string, string> = {
  improving: '提升中',
  stable: '稳定',
  declining: '下降',
  unknown: '暂无趋势',
}

const TREND_COLORS: Record<string, string> = {
  improving: 'green',
  stable: 'blue',
  declining: 'red',
  unknown: 'default',
}

const SUBJECT_TYPE_LABELS: Record<string, string> = {
  finding: '问题',
  strength: '优势',
  behavior_signal: '行为信号',
  communication_pattern: '表达模式',
  thinking_pattern: '思维模式',
}

const CORRECTION_LABELS: Record<string, string> = {
  MARK_INVALID: '标记错误',
  ARCHIVE: '归档',
  MERGE: '合并',
  RESTORE: '撤销修正',
}

interface CorrectionModalState {
  action: MemoryCorrectionType
  targetKey: string
  targetType: 'finding' | 'topic_mastery' | 'memory_event'
  title: string
  reversalId?: number
}

function formatDate(value: string | null | undefined): string {
  if (!value) return '-'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function getErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  if (error instanceof Error) return error.message
  return '加载失败，请稍后重试'
}

function statusTag(status: string) {
  return (
    <Tag color={FINDING_STATUS_COLORS[status] ?? 'default'}>
      {FINDING_STATUS_LABELS[status] ?? status}
    </Tag>
  )
}

function subjectLabel(value: string): string {
  return SUBJECT_TYPE_LABELS[value] ?? value
}

function eventLabel(value: string): string {
  return value.replace('REVIEW_', '')
}

function clampScore(value: number): number {
  return Math.max(0, Math.min(100, value))
}

export default function MemoryPage() {
  const [profile, setProfile] = useState<MemoryProfileResponse | null>(null)
  const [events, setEvents] = useState<MemoryEvent[]>([])
  const [eventTotal, setEventTotal] = useState(0)
  const [corrections, setCorrections] = useState<MemoryCorrection[]>([])
  const [correctionTotal, setCorrectionTotal] = useState(0)
  const [profilePage, setProfilePage] = useState(1)
  const [eventPage, setEventPage] = useState(1)
  const [correctionPage, setCorrectionPage] = useState(1)
  const [findingStatus, setFindingStatus] = useState<MemoryFindingStatus | undefined>()
  const [subjectType, setSubjectType] = useState<MemorySubjectType | undefined>()
  const [activeTab, setActiveTab] = useState('events')
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')
  const [selectedFinding, setSelectedFinding] = useState<MemoryFinding | null>(null)
  const [correctionModal, setCorrectionModal] = useState<CorrectionModalState | null>(null)
  const [correctionReason, setCorrectionReason] = useState('')
  const [mergeTarget, setMergeTarget] = useState('')
  const [submittingCorrection, setSubmittingCorrection] = useState(false)
  const [messageApi, contextHolder] = message.useMessage()

  const loadData = useCallback(async () => {
    setError('')
    setRefreshing(true)
    try {
      const [nextProfile, nextEvents, nextCorrections] = await Promise.all([
        getMemoryProfile({
          findingStatus,
          subjectType,
          page: profilePage,
          pageSize: PAGE_SIZE,
        }),
        listMemoryEvents({ page: eventPage, pageSize: PAGE_SIZE }),
        listMemoryCorrections({ page: correctionPage, pageSize: PAGE_SIZE }),
      ])
      setProfile(nextProfile)
      setEvents(nextEvents.items)
      setEventTotal(nextEvents.total)
      setCorrections(nextCorrections.items)
      setCorrectionTotal(nextCorrections.total)
    } catch (loadError) {
      setError(getErrorMessage(loadError))
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [correctionPage, eventPage, findingStatus, profilePage, subjectType])

  useEffect(() => {
    void loadData()
  }, [loadData])

  const findingOptions = useMemo(
    () => (profile?.findings ?? []).map((finding) => ({
      value: finding.canonicalFingerprint,
      label: finding.title || finding.canonicalFingerprint,
    })),
    [profile?.findings],
  )

  const openCorrection = useCallback((state: CorrectionModalState) => {
    setCorrectionModal(state)
    setCorrectionReason('')
    setMergeTarget('')
  }, [])

  const closeCorrection = useCallback(() => {
    if (submittingCorrection) return
    setCorrectionModal(null)
    setCorrectionReason('')
    setMergeTarget('')
  }, [submittingCorrection])

  const submitCorrection = useCallback(async () => {
    if (!correctionModal) return
    const reason = correctionReason.trim()
    if (!reason) {
      messageApi.warning('请填写修正原因')
      return
    }
    if (correctionModal.action === 'MERGE' && !mergeTarget) {
      messageApi.warning('请选择合并目标')
      return
    }

    setSubmittingCorrection(true)
    try {
      await createMemoryCorrection(
        {
          correctionType: correctionModal.action,
          targetType: correctionModal.targetType,
          targetKey: correctionModal.targetKey,
          mergeTargetFingerprint: correctionModal.action === 'MERGE' ? mergeTarget : null,
          reversalOfCorrectionEventId: correctionModal.reversalId ?? null,
          reason,
        },
        `admin-memory-${correctionModal.action.toLowerCase()}-${Date.now()}`,
      )
      messageApi.success('修正已记录')
      closeCorrection()
      await loadData()
    } catch (submitError) {
      messageApi.error(getErrorMessage(submitError))
    } finally {
      setSubmittingCorrection(false)
    }
  }, [closeCorrection, correctionModal, correctionReason, loadData, mergeTarget, messageApi])

  const findingColumns: ColumnsType<MemoryFinding> = [
    {
      title: '问题 / 信号',
      key: 'finding',
      render: (_, record) => (
        <Space direction="vertical" size={0}>
          <Typography.Text strong>{record.title || record.canonicalFingerprint}</Typography.Text>
          <Typography.Text type="secondary" className="text-xs">
            {subjectLabel(record.subjectType)} · {record.canonicalFingerprint}
          </Typography.Text>
        </Space>
      ),
    },
    { title: '状态', dataIndex: 'status', key: 'status', width: 100, render: statusTag },
    { title: '严重度', dataIndex: 'severity', key: 'severity', width: 90, render: (value: string) => value || '-' },
    {
      title: '置信度',
      dataIndex: 'confidence',
      key: 'confidence',
      width: 150,
      render: (value: number) => (
        <Progress percent={Math.round(clampScore(value * 100))} size="small" format={(percent) => `${percent}%`} />
      ),
    },
    { title: '出现 / 证据', key: 'counts', width: 110, render: (_, record) => `${record.timesSeen} / ${record.evidenceCount}` },
    {
      title: '最近出现',
      dataIndex: 'lastSeenAt',
      key: 'lastSeenAt',
      width: 170,
      render: formatDate,
    },
    {
      title: '操作',
      key: 'actions',
      fixed: 'right',
      width: 130,
      render: (_, record) => (
        <Space size={0}>
          <Tooltip title="查看详情">
            <Button aria-label="查看详情" type="text" icon={<EyeOutlined />} onClick={() => setSelectedFinding(record)} />
          </Tooltip>
          {record.status !== 'invalid' && record.status !== 'archived' && (
            <>
              <Tooltip title="标记错误">
                <Button
                  aria-label="标记错误"
                  type="text"
                  danger
                  icon={<WarningOutlined />}
                  onClick={() => openCorrection({ action: 'MARK_INVALID', targetKey: record.canonicalFingerprint, targetType: 'finding', title: record.title })}
                />
              </Tooltip>
              <Tooltip title="归档">
                <Button
                  aria-label="归档"
                  type="text"
                  icon={<FolderOpenOutlined />}
                  onClick={() => openCorrection({ action: 'ARCHIVE', targetKey: record.canonicalFingerprint, targetType: 'finding', title: record.title })}
                />
              </Tooltip>
              <Tooltip title="合并">
                <Button
                  aria-label="合并"
                  type="text"
                  icon={<MergeCellsOutlined />}
                  onClick={() => openCorrection({ action: 'MERGE', targetKey: record.canonicalFingerprint, targetType: 'finding', title: record.title })}
                />
              </Tooltip>
            </>
          )}
        </Space>
      ),
    },
  ]

  const topicColumns: ColumnsType<MemoryTopic> = [
    {
      title: '主题',
      key: 'topic',
      render: (_, record) => (
        <Space direction="vertical" size={0}>
          <Typography.Text strong>{record.topicLabel || record.topicKey}</Typography.Text>
          <Typography.Text type="secondary" className="text-xs">{record.topicKey}</Typography.Text>
        </Space>
      ),
    },
    {
      title: '掌握度',
      dataIndex: 'masteryScore',
      key: 'masteryScore',
      width: 180,
      render: (value: number) => (
        <Progress percent={Math.round(clampScore(value))} size="small" format={(percent) => `${percent}%`} />
      ),
    },
    {
      title: '趋势',
      dataIndex: 'trend',
      key: 'trend',
      width: 100,
      render: (value: string) => <Tag color={TREND_COLORS[value] ?? 'default'}>{TREND_LABELS[value] ?? value}</Tag>,
    },
    {
      title: '置信度',
      dataIndex: 'confidence',
      key: 'confidence',
      width: 100,
      render: (value: number) => `${Math.round(value * 100)}%`,
    },
    { title: '出现 / 证据', key: 'counts', width: 110, render: (_, record) => `${record.timesSeen} / ${record.evidenceCount}` },
    { title: '最近评估', dataIndex: 'lastSeenAt', key: 'lastSeenAt', width: 170, render: formatDate },
  ]

  const eventTimelineItems = events.map((event) => ({
    color: event.eventStatus === 'effective' ? 'blue' : 'gray',
    children: (
      <div className="pb-2">
        <Space wrap size={[8, 4]}>
          <Typography.Text strong>#{event.ownerSequence}</Typography.Text>
          <Tag>{eventLabel(event.eventType)}</Tag>
          <Tag color={event.eventStatus === 'effective' ? 'green' : 'default'}>{event.eventStatus}</Tag>
          <Typography.Text type="secondary">{formatDate(event.createdAt)}</Typography.Text>
        </Space>
        <div className="mt-2 text-sm text-slate-600">
          review {event.reviewId} · 候选 {event.acceptedCandidateCount}/{event.candidateCount} · 拒绝 {event.rejectedCandidateCount}
        </div>
        <Typography.Text type="secondary" code className="text-xs">
          hash {event.normalizedInputHash.slice(0, 12)}… · {event.memorySchemaVersion}
        </Typography.Text>
      </div>
    ),
  }))

  const correctionTimelineItems = corrections.map((correction) => ({
    color: correction.correctionType === 'RESTORE' ? 'green' : 'orange',
    children: (
      <div className="pb-2">
        <Space wrap size={[8, 4]}>
          <Typography.Text strong>#{correction.ownerSequence}</Typography.Text>
          <Tag color={correction.correctionType === 'RESTORE' ? 'green' : 'orange'}>
            {CORRECTION_LABELS[correction.correctionType] ?? correction.correctionType}
          </Tag>
          <Typography.Text type="secondary">{formatDate(correction.createdAt)}</Typography.Text>
        </Space>
        <div className="mt-2 text-sm text-slate-600">
          {correction.targetType} · {correction.targetKey}
          {correction.mergeTargetFingerprint ? ` → ${correction.mergeTargetFingerprint}` : ''}
        </div>
        <Typography.Paragraph className="!mb-0 mt-1 whitespace-pre-wrap text-sm text-slate-700">
          {correction.reason}
        </Typography.Paragraph>
        {correction.correctionType !== 'RESTORE' && (
          <Tooltip title="撤销这条修正">
            <Button
              aria-label="撤销这条修正"
              type="link"
              size="small"
              icon={<RollbackOutlined />}
              onClick={() => openCorrection({
                action: 'RESTORE',
                targetKey: correction.targetKey,
                targetType: correction.targetType as 'finding' | 'topic_mastery' | 'memory_event',
                title: correction.targetKey,
                reversalId: correction.correctionEventId,
              })}
            >
              撤销修正
            </Button>
          </Tooltip>
        )}
      </div>
    ),
  }))

  return (
    <main className="min-h-full bg-slate-50 p-4 sm:p-6">
      {contextHolder}
      <Space direction="vertical" size={16} className="w-full">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <Typography.Title level={3} className="!mb-1">长期记忆</Typography.Title>
            <Typography.Text type="secondary">
              投影 #{profile?.projectionVersion ?? '-'} · 重放于 {formatDate(profile?.replayedAt)}
            </Typography.Text>
          </div>
          <Tooltip title="刷新">
            <Button aria-label="刷新长期记忆" icon={<ReloadOutlined />} loading={refreshing} onClick={() => void loadData()} />
          </Tooltip>
        </div>

        {error && <Alert type="error" showIcon message={error} />}

        <Row gutter={[16, 16]}>
          <Col xs={24} sm={8}>
            <Card size="small"><Typography.Text type="secondary">主题</Typography.Text><Typography.Title level={3} className="!mb-0">{profile?.totalTopics ?? 0}</Typography.Title></Card>
          </Col>
          <Col xs={24} sm={8}>
            <Card size="small"><Typography.Text type="secondary">画像事实</Typography.Text><Typography.Title level={3} className="!mb-0">{profile?.totalFindings ?? 0}</Typography.Title></Card>
          </Col>
          <Col xs={24} sm={8}>
            <Card size="small"><Typography.Text type="secondary">修正记录</Typography.Text><Typography.Title level={3} className="!mb-0">{correctionTotal}</Typography.Title></Card>
          </Col>
        </Row>

        <Card title="主题掌握度" loading={loading}>
          <Table<MemoryTopic>
            rowKey="topicKey"
            columns={topicColumns}
            dataSource={profile?.topics ?? []}
            pagination={false}
            scroll={{ x: 760 }}
            locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无主题记录" /> }}
          />
        </Card>

        <Card
          title="画像事实"
          loading={loading}
          extra={(
            <Space wrap>
              <Select
                allowClear
                placeholder="状态"
                value={findingStatus}
                style={{ width: 120 }}
                options={Object.entries(FINDING_STATUS_LABELS).map(([value, label]) => ({ value, label }))}
                onChange={(value) => { setProfilePage(1); setFindingStatus(value as MemoryFindingStatus | undefined) }}
              />
              <Select
                allowClear
                placeholder="类型"
                value={subjectType}
                style={{ width: 130 }}
                options={Object.entries(SUBJECT_TYPE_LABELS).map(([value, label]) => ({ value, label }))}
                onChange={(value) => { setProfilePage(1); setSubjectType(value as MemorySubjectType | undefined) }}
              />
            </Space>
          )}
        >
          <Table<MemoryFinding>
            rowKey="canonicalFingerprint"
            columns={findingColumns}
            dataSource={profile?.findings ?? []}
            pagination={false}
            scroll={{ x: 980 }}
            locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无画像事实" /> }}
          />
          {(profile?.totalFindings ?? 0) > PAGE_SIZE && (
            <div className="mt-4 flex justify-end">
              <Pagination current={profilePage} pageSize={PAGE_SIZE} total={profile?.totalFindings} showSizeChanger={false} onChange={setProfilePage} />
            </div>
          )}
        </Card>

        <Card title={<Space><HistoryOutlined />变更时间线</Space>}>
          <Tabs
            activeKey={activeTab}
            onChange={setActiveTab}
            items={[
              {
                key: 'events',
                label: `事件 ${eventTotal}`,
                children: (
                  <>
                    {eventTimelineItems.length ? <Timeline items={eventTimelineItems} /> : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无事件记录" />}
                    {eventTotal > PAGE_SIZE && <Pagination current={eventPage} pageSize={PAGE_SIZE} total={eventTotal} showSizeChanger={false} onChange={setEventPage} />}
                  </>
                ),
              },
              {
                key: 'corrections',
                label: `人工修正 ${correctionTotal}`,
                children: (
                  <>
                    {correctionTimelineItems.length ? <Timeline items={correctionTimelineItems} /> : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无人工修正" />}
                    {correctionTotal > PAGE_SIZE && <Pagination current={correctionPage} pageSize={PAGE_SIZE} total={correctionTotal} showSizeChanger={false} onChange={setCorrectionPage} />}
                  </>
                ),
              },
            ]}
          />
        </Card>
      </Space>

      <Drawer
        title={selectedFinding?.title || selectedFinding?.canonicalFingerprint}
        open={Boolean(selectedFinding)}
        onClose={() => setSelectedFinding(null)}
        width="min(520px, calc(100vw - 24px))"
      >
        {selectedFinding && (
          <Space direction="vertical" size={18} className="w-full">
            <Descriptions column={1} size="small" bordered>
              <Descriptions.Item label="状态">{statusTag(selectedFinding.status)}</Descriptions.Item>
              <Descriptions.Item label="类型">{subjectLabel(selectedFinding.subjectType)}</Descriptions.Item>
              <Descriptions.Item label="指纹"><Typography.Text code>{selectedFinding.canonicalFingerprint}</Typography.Text></Descriptions.Item>
              <Descriptions.Item label="严重度">{selectedFinding.severity || '-'}</Descriptions.Item>
              <Descriptions.Item label="置信度">{Math.round(selectedFinding.confidence * 100)}%</Descriptions.Item>
              <Descriptions.Item label="出现次数">{selectedFinding.timesSeen}</Descriptions.Item>
              <Descriptions.Item label="证据数">{selectedFinding.evidenceCount}</Descriptions.Item>
              <Descriptions.Item label="首次出现">{formatDate(selectedFinding.firstSeenAt)}</Descriptions.Item>
              <Descriptions.Item label="最近出现">{formatDate(selectedFinding.lastSeenAt)}</Descriptions.Item>
            </Descriptions>
            <div>
              <Typography.Text strong>观察</Typography.Text>
              <Typography.Paragraph className="mt-2 whitespace-pre-wrap">{selectedFinding.observation || '-'}</Typography.Paragraph>
            </div>
            <div>
              <Typography.Text strong>别名</Typography.Text>
              <div className="mt-2 flex flex-wrap gap-2">
                {selectedFinding.aliases.length ? selectedFinding.aliases.map((alias) => <Tag key={alias}>{alias}</Tag>) : <Typography.Text type="secondary">暂无别名</Typography.Text>}
              </div>
            </div>
          </Space>
        )}
      </Drawer>

      <Modal
        title={`${correctionModal ? CORRECTION_LABELS[correctionModal.action] : ''}：${correctionModal?.title ?? ''}`}
        open={Boolean(correctionModal)}
        onCancel={closeCorrection}
        onOk={() => void submitCorrection()}
        okText="提交修正"
        cancelText="取消"
        confirmLoading={submittingCorrection}
      >
        <Space direction="vertical" size={12} className="w-full">
          {correctionModal?.action === 'MERGE' && (
            <Select
              showSearch
              className="w-full"
              placeholder="选择合并目标"
              value={mergeTarget || undefined}
              options={findingOptions.filter((option) => option.value !== correctionModal.targetKey)}
              onChange={setMergeTarget}
              optionFilterProp="label"
            />
          )}
          <Input.TextArea
            autoSize={{ minRows: 3, maxRows: 6 }}
            value={correctionReason}
            onChange={(event) => setCorrectionReason(event.target.value)}
            placeholder="填写修正原因"
            maxLength={500}
            showCount
          />
        </Space>
      </Modal>
    </main>
  )
}
