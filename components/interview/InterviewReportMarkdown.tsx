'use client'

import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

import styles from './InterviewReportMarkdown.module.css'

type InterviewReportMarkdownProps = {
  content: string
  summaryOnly?: boolean
}

const QUESTION_REVIEW_HEADING = /^##\s+逐题复盘\s*$/m

function getSummaryContent(content: string) {
  const heading = content.match(QUESTION_REVIEW_HEADING)
  if (!heading || heading.index === undefined) return content
  return content.slice(0, heading.index).trim()
}

export function InterviewReportMarkdown({
  content,
  summaryOnly = false,
}: InterviewReportMarkdownProps) {
  const displayContent = summaryOnly ? getSummaryContent(content) : content

  if (!displayContent) return null

  return (
    <div className={styles.report}>
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{displayContent}</ReactMarkdown>
    </div>
  )
}
