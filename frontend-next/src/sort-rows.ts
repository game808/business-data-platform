/** 通用排序：空值始终排在最后，数字按大小、字符串按本地化比较。 */
export type SortDirection = 'asc' | 'desc'

export function sortRows<T>(rows: T[], select: (row: T) => number | string | null | undefined, direction: SortDirection): T[] {
  const factor = direction === 'asc' ? 1 : -1
  return [...rows].sort((left, right) => {
    const a = select(left)
    const b = select(right)
    const aMissing = a == null || (typeof a === 'number' && !Number.isFinite(a))
    const bMissing = b == null || (typeof b === 'number' && !Number.isFinite(b))
    if (aMissing && bMissing) return 0
    if (aMissing) return 1
    if (bMissing) return -1
    if (typeof a === 'number' && typeof b === 'number') return (a - b) * factor
    return String(a).localeCompare(String(b), 'zh-CN') * factor
  })
}
