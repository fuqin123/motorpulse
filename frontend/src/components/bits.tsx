/* 通用小组件：状态徽标、KPI 带、指标格子 */
import { Badge } from 'antd'
import { statusMeta, levelMeta, operatingMeta } from '../styles/theme'
import { num } from '../shared/format'

export function StatusDot({ status, text }: { status: string; text?: string }) {
  const m = statusMeta[status] ?? statusMeta.off
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
      <Badge color={m.color} text={<span style={{ color: m.color, fontSize: 12 }}>{text ?? m.label}</span>} />
    </span>
  )
}

export function LevelTag({ level }: { level: string }) {
  const m = levelMeta[level] ?? levelMeta.info
  return (
    <span style={{
      background: m.bg, color: m.color, borderRadius: 6, padding: '1px 8px',
      fontSize: 12, fontWeight: 600,
    }}>{m.label}</span>
  )
}

export function OperatingTag({ state }: { state: string | null }) {
  const label = operatingMeta[state ?? 'off'] ?? '—'
  const color = state === 'running' ? '#0F7B52' : state === 'standby' ? '#A85A05' : '#5A6B84'
  return (
    <span style={{ color, fontSize: 12, border: `1px solid ${color}33`, borderRadius: 6, padding: '0 6px' }}>{label}</span>
  )
}

export function KpiCard({ title, value, unit, sub, accent }: {
  title: string
  value: string | number
  unit?: string
  sub?: string
  accent?: string
}) {
  return (
    <div style={{
      background: '#fff', border: '1px solid #E2E8F0', borderRadius: 12,
      padding: '12px 16px', minWidth: 0,
    }}>
      <div style={{ fontSize: 12, color: '#667085' }}>{title}</div>
      <div style={{ fontSize: 24, fontWeight: 700, letterSpacing: -0.5, fontVariantNumeric: 'tabular-nums', color: accent ?? '#0B1220', lineHeight: '32px' }}>
        {value}
        {unit && <span style={{ fontSize: 13, fontWeight: 500, color: '#667085', marginLeft: 3 }}>{unit}</span>}
      </div>
      {sub && <div style={{ fontSize: 12, color: '#667085', marginTop: 0 }}>{sub}</div>}
    </div>
  )
}

export function MetricRow({ label, value, unit }: { label: string; value: number | string | null | undefined; unit?: string }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', padding: '6px 0', borderBottom: '1px dashed #EDF1F6' }}>
      <span style={{ color: '#667085', fontSize: 12 }}>{label}</span>
      <span style={{ fontVariantNumeric: 'tabular-nums', fontWeight: 600 }}>
        {typeof value === 'number' ? num(value) : (value ?? '—')}
        {unit && <span style={{ color: '#667085', fontWeight: 400, marginLeft: 3, fontSize: 12 }}>{unit}</span>}
      </span>
    </div>
  )
}

/** 状态分段条（ok/warn/crit/off 占比） */
export function StatusBar({ counts, total }: { counts: Record<string, number>; total: number }) {
  if (!total) return null
  const seg = (k: string, color: string) =>
    counts[k] ? <i key={k} style={{ width: `${(counts[k] / total) * 100}%`, background: color, height: 4, display: 'inline-block' }} /> : null
  return (
    <div style={{ display: 'flex', borderRadius: 4, overflow: 'hidden', gap: 1 }}>
      {seg('ok', '#0F7B52')}
      {seg('warn', '#A85A05')}
      {seg('crit', '#B32248')}
      {seg('off', '#5A6B84')}
    </div>
  )
}
