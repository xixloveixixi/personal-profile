'use client'

import { useCallback, useEffect, useState } from 'react'
import type { Key } from 'react'
import Link from 'next/link'
import { Alert, Button, Card, Input, message, Popconfirm, Select, Space, Table, Tag, Typography } from 'antd'
import { DeleteOutlined } from '@ant-design/icons'
import type { ColumnsType } from 'antd/es/table'

import {
  batchDeleteInterviewReviews,
  listInterviewReviews,
  type InterviewReviewListItem,
} from '@/lib/api/private'
import { ApiError } from '@/lib/api/client'

const PAGE_SIZE = 20

function formatDate(value: string | null) {
  if (!value) return '-'
  return new Date(value).toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export default function InterviewReviewsPage() {
  const [items, setItems] = useState<InterviewReviewListItem[]>([])
  const [page, setPage] = useState(1)
  const [total, setTotal] = useState(0)
  const [keyword, setKeyword] = useState('')
  const [status, setStatus] = useState('')
  const [loading, setLoading] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [selectedRowKeys, setSelectedRowKeys] = useState<Key[]>([])
  const [error, setError] = useState('')
  const [messageApi, contextHolder] = message.useMessage()

  const loadReviews = useCallback(async (nextPage: number, nextKeyword = keyword, nextStatus = status) => {
    setLoading(true)
    setError('')
    setSelectedRowKeys([])
    try {
      const result = await listInterviewReviews({
        page: nextPage,
        pageSize: PAGE_SIZE,
        keyword: nextKeyword.trim() || undefined,
        status: nextStatus || undefined,
      })
      setItems(result.items)
      setPage(result.page)
      setTotal(result.total)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '加载复盘列表失败')
    } finally {
      setLoading(false)
    }
  }, [keyword, status])

  useEffect(() => {
    void loadReviews(1)
  }, [loadReviews])

  const columns: ColumnsType<InterviewReviewListItem> = [
    {
      title: '标题',
      dataIndex: 'title',
      key: 'title',
      render: (value: string, record) => (
        <Link href={`/admin/learning/interview-reviews/${record.id}`}>
          {value}
        </Link>
      ),
    },
    { title: '公司', dataIndex: 'company', key: 'company', render: (value: string) => value || '-' },
    { title: '岗位', dataIndex: 'position', key: 'position', render: (value: string) => value || '-' },
    { title: '轮次', dataIndex: 'interviewRound', key: 'interviewRound', render: (value: string) => value || '-' },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      render: (value: string) => <Tag color={value === 'ready' ? 'blue' : value === 'completed' ? 'green' : 'default'}>{value}</Tag>,
    },
    { title: '问题数', dataIndex: 'questionCount', key: 'questionCount', width: 90 },
    { title: '更新时间', dataIndex: 'updatedAt', key: 'updatedAt', render: formatDate },
  ]

  const search = () => {
    void loadReviews(1)
  }

  const handleBatchDelete = async () => {
    const ids = selectedRowKeys.map(Number).filter((id) => Number.isSafeInteger(id) && id > 0)
    if (ids.length === 0) return

    setDeleting(true)
    setError('')
    try {
      await batchDeleteInterviewReviews(ids)
      const remainingTotal = Math.max(0, total - ids.length)
      const lastPage = Math.max(1, Math.ceil(remainingTotal / PAGE_SIZE))
      const nextPage = Math.min(page, lastPage)
      messageApi.success(`已删除 ${ids.length} 条面试复盘`)
      await loadReviews(nextPage)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '批量删除复盘失败')
    } finally {
      setDeleting(false)
    }
  }

  return (
    <main className="min-h-screen bg-slate-50 p-6">
      {contextHolder}
      <Space direction="vertical" size={16} className="w-full">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <Typography.Title level={3} className="!mb-1">面试复盘</Typography.Title>
            <Typography.Text type="secondary">管理问答草稿与校正内容</Typography.Text>
          </div>
          <Space>
            <Popconfirm
              title="确认批量删除？"
              description={`将删除选中的 ${selectedRowKeys.length} 条面试复盘，删除后不可恢复。`}
              okText="确认删除"
              cancelText="取消"
              okButtonProps={{ danger: true, loading: deleting }}
              onConfirm={() => void handleBatchDelete()}
            >
              <Button
                danger
                icon={<DeleteOutlined />}
                disabled={selectedRowKeys.length === 0 || deleting}
                loading={deleting}
              >
                批量删除
              </Button>
            </Popconfirm>
            <Link href="/admin/learning/interview-reviews/new">
              <Button type="primary">新建复盘</Button>
            </Link>
          </Space>
        </div>

        <Card>
          <Space wrap>
            <Input
              placeholder="搜索标题、公司或岗位"
              value={keyword}
              onChange={(event) => setKeyword(event.target.value)}
              onPressEnter={search}
              allowClear
              style={{ width: 260 }}
            />
            <Select
              value={status || undefined}
              placeholder="全部状态"
              allowClear
              onChange={(value) => {
                const next = value ?? ''
                setStatus(next)
                void loadReviews(1, keyword, next)
              }}
              options={[
                { value: 'draft', label: '草稿' },
                { value: 'parsing', label: '解析中' },
                { value: 'ready', label: '待分析' },
                { value: 'failed', label: '失败' },
                { value: 'completed', label: '已完成' },
              ]}
              style={{ width: 140 }}
            />
            <Button onClick={search}>查询</Button>
          </Space>
        </Card>

        {error && <Alert type="error" showIcon message={error} />}

        <Card>
          <Table
            rowKey="id"
            rowSelection={{
              selectedRowKeys,
              onChange: (keys) => setSelectedRowKeys(keys),
            }}
            columns={columns}
            dataSource={items}
            loading={loading}
            locale={{ emptyText: '暂无面试复盘' }}
            pagination={{
              current: page,
              pageSize: PAGE_SIZE,
              total,
              showSizeChanger: false,
              onChange: (nextPage) => void loadReviews(nextPage),
            }}
          />
        </Card>
      </Space>
    </main>
  )
}
