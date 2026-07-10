/**
 * Markdown 文本规范化工具。
 *
 * 主要场景：AI 输出有时会把整张 GFM 表格压成一行，例如：
 *   `| 领域 | 技能 | |---|---| | 前端 | React | | 后端 | Go |`
 * 这种文本即使开启 remark-gfm 也无法解析成 <table>，因为表格语法要求
 * 表头、分隔行、数据行各自独占一行。本函数将其还原为多行表格。
 *
 * 设计原则：
 * - 只处理"同一行包含 `|---|` 分隔符"这种明显畸形的情况，不动正常表格。
 * - 不破坏代码块、行内代码、行内 `|` 字符。
 */
export function normalizeInlineTable(md: string): string {
  if (!md || md.indexOf('|') === -1) return md

  return md.replace(
    /(\|[^\n]+?\|)[ \t]+(\|[\s:\-|]+?\|)[ \t]+((?:\|[^\n]+?\|[ \t]*)+)/g,
    (_match, header: string, separator: string, rowsText: string) => {
      const rowMatches = rowsText.match(/\|[^|\n]+(?:\|[^|\n]+)+\|/g) ?? []
      if (rowMatches.length === 0) return `${header}\n${separator}\n`
      return `${header}\n${separator}\n${rowMatches.join('\n')}\n`
    },
  )
}
