/* 展示工具：时区（Asia/Shanghai）、状态、数值格式 */
import dayjs from 'dayjs'
import utc from 'dayjs/plugin/utc'
import timezone from 'dayjs/plugin/timezone'
import { statusMeta } from '../styles/theme'

dayjs.extend(utc)
dayjs.extend(timezone)

export const TZ = 'Asia/Shanghai'

export function fmtTime(v?: string | null, fmt = 'HH:mm'): string {
  if (!v) return '—'
  return dayjs(v).tz(TZ).format(fmt)
}

export function fmtDateTime(v?: string | null): string {
  return fmtTime(v, 'MM-DD HH:mm')
}

export function fmtFull(v?: string | null): string {
  return fmtTime(v, 'YYYY-MM-DD HH:mm:ss')
}

export function fmtDuration(ms?: number | null): string {
  if (ms == null) return '—'
  if (ms < 1000) return `${ms}ms`
  const s = Math.round(ms / 1000)
  if (s < 60) return `${s} 秒`
  const m = Math.floor(s / 60)
  return `${m} 分 ${s % 60} 秒`
}

export function sinceNow(v?: string | null): string {
  if (!v) return '—'
  const diff = dayjs().diff(dayjs(v), 'minute')
  if (diff < 1) return '刚刚'
  if (diff < 60) return `${diff} 分钟前`
  const h = Math.floor(diff / 60)
  if (h < 24) return `${h} 小时前`
  return `${Math.floor(h / 24)} 天前`
}

export function num(v: number | null | undefined, digits = 1): string {
  if (v == null) return '—'
  return v.toFixed(digits)
}

export function statusLabel(s?: string | null): string {
  return statusMeta[s ?? 'off']?.label ?? '—'
}

export const RULE_LABELS: Record<string, string> = {
  temp_over: '温度越限',
  temp_warn: '温度接近上限',
  overload: '过载',
  imbalance: '三相不平衡',
  vib_over: '振动超标',
  vib_rise: '振动上升',
  temp_rise: '温升速率偏高',
  baseline_temp: '温度偏离基线',
  baseline_current: '电流偏离基线',
  baseline_vib: '振动偏离基线',
  gateway_offline: '网关离线',
  sensor_comm: '传感器通信异常',
}

export function ruleLabel(r?: string | null): string {
  return RULE_LABELS[r ?? ''] ?? (r ?? '—')
}

export const POWER_META: Record<string, { name: string; range: string; color: string }> = {
  H: { name: '大功率', range: '≥ 800 kW', color: '#B32248' },
  M: { name: '中功率', range: '200–800 kW', color: '#A85A05' },
  L: { name: '小功率', range: '< 200 kW', color: '#0F7B52' },
}

export const ERROR_TYPE_LABELS: Record<string, string> = {
  connect_failed: '连接失败',
  timeout: '读取超时',
  no_response: '从站无响应',
  exception: 'Modbus 异常',
  bad_value: '数值异常',
}
