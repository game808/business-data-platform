/** 利润率阈值分档：固定阈值而非相对色阶，保证不同月份/产品颜色含义一致。 */
export type MarginBand = {
  key: 'strong' | 'healthy' | 'thin' | 'loss' | 'deep-loss'
  label: string
  /** 该档位的下界（百分比，含） */
  from: number
}

export const marginBands: MarginBand[] = [
  { key: 'strong', label: '≥15% 强健', from: 15 },
  { key: 'healthy', label: '0–15% 健康', from: 0 },
  { key: 'thin', label: '-10–0% 偏薄', from: -10 },
  { key: 'loss', label: '-30–-10% 亏损', from: -30 },
  { key: 'deep-loss', label: '<-30% 深度亏损', from: Number.NEGATIVE_INFINITY },
]

/** margin 传入 0–1 的小数；返回该值所处的档位。 */
export function marginBand(margin: number | null | undefined): MarginBand | null {
  if (margin == null || !Number.isFinite(margin)) return null
  const percent = margin * 100
  return marginBands.find(band => percent >= band.from) ?? marginBands[marginBands.length - 1]
}

export function marginClass(margin: number | null | undefined): string {
  const band = marginBand(margin)
  return band ? `profit-margin profit-margin-${band.key}` : 'profit-margin profit-margin-neutral'
}

/** 退费率相对预测的偏离档位：超过预测 5 个百分点算显著超退。 */
export function refundDeviation(actual: number | null | undefined, predicted: number | null | undefined): 'none' | 'over' | 'over-heavy' | 'under' {
  if (actual == null || predicted == null) return 'none'
  if (actual > predicted + 5) return 'over-heavy'
  if (actual > predicted) return 'over'
  return actual < predicted ? 'under' : 'none'
}
