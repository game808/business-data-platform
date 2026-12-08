import {ArrowDown, ArrowUp} from 'lucide-react'
import type {SortDirection} from '../sort-rows'

export type SortOption = {key: string, label: string}

/** 排序控件：先选依据，再切换升降序，样式与既有筛选区一致。 */
export default function SortControl({options, value, direction, onChange, onDirectionChange}:{
  options: SortOption[]
  value: string
  direction: SortDirection
  onChange: (key: string) => void
  onDirectionChange: (direction: SortDirection) => void
}) {
  const next = direction === 'asc' ? 'desc' : 'asc'
  const label = direction === 'asc' ? '升序' : '降序'
  return (
    <div className="sort-control">
      <label>排序<select value={value} onChange={event => onChange(event.target.value)}>
        {options.map(option => <option key={option.key} value={option.key}>{option.label}</option>)}
      </select></label>
      <button type="button" className="sort-direction" onClick={() => onDirectionChange(next)}
        aria-label={`当前${label}，点击切换为${next === 'asc' ? '升序' : '降序'}`} title={`当前${label}`}>
        {direction === 'asc' ? <ArrowUp size={15}/> : <ArrowDown size={15}/>}{label}
      </button>
    </div>
  )
}
