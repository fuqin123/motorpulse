/* 对比分析：温度×负载散点（可切相对阈值） / 状态分布 / 产线×小时热力 / 功率对比 / 近 7 天告警 */
import { useMemo, useState } from 'react'
import { Segmented, Spin } from 'antd'
import { EChart } from '../components/EChart'
import { useScatter, useAnalysisStatus, useHeat, usePowerCompare, useAlarmWeek } from '../shared/api/hooks'
import { POWER_META } from '../shared/format'
import { colors } from '../styles/theme'

export default function AnalysisPage() {
  const [mode, setMode] = useState<'threshold' | 'absolute'>('threshold')
  const scatter = useScatter(mode)
  const status = useAnalysisStatus()
  const heat = useHeat()
  const power = usePowerCompare()
  const week = useAlarmWeek()

  const scatterOption = useMemo(() => {
    const items = scatter.data?.items ?? []
    return {
      grid: { left: 52, right: 20, top: 30, bottom: 28 },
      tooltip: {
        formatter: (p: { data: { code: string; name: string; tempPct: number; loadPct: number } }) =>
          `${p.data.code} ${p.data.name}：温度 ${p.data.tempPct}% / 负载 ${p.data.loadPct}%`,
      },
      xAxis: { type: 'value', name: mode === 'threshold' ? '温度 / 上限 (%)' : '温度 ℃', max: mode === 'threshold' ? Math.max(110, Math.ceil(Math.max(...items.map((i) => i.tempPct), 0) / 10) * 10) : null, axisLabel: { fontSize: 10 } },
      yAxis: { type: 'value', name: '负载率 %', max: 100, axisLabel: { fontSize: 10 } },
      visualMap: {
        show: false, dimension: 0,
        pieces: mode === 'threshold'
          ? [{ gt: 100, color: colors.crit }, { lte: 100, gt: 90, color: colors.warn }, { lte: 90, color: colors.ok }]
          : [],
      },
      series: [{
        type: 'scatter', symbolSize: 10,
        data: items.map((i) => ({
          value: [i.tempPct, i.loadPct],
          code: i.code, name: i.name,
          itemStyle: { color: { ok: colors.ok, warn: colors.warn, crit: colors.crit, off: colors.off }[i.status], opacity: 0.85 },
        })),
        markLine: mode === 'threshold' ? {
          silent: true, symbol: 'none', lineStyle: { color: colors.crit, type: 'dashed' },
          label: { formatter: '上限', fontSize: 10 },
          data: [{ xAxis: 100 }],
        } : undefined,
      }],
    }
  }, [scatter.data, mode])

  const statusOption = useMemo(() => {
    const st = status.data?.status ?? {}
    return {
      tooltip: {},
      series: [{
        type: 'pie', radius: ['45%', '75%'],
        itemStyle: { borderRadius: 4 },
        label: { fontSize: 11, formatter: '{b} {c}' },
        data: [
          { name: '正常', value: st.ok ?? 0, itemStyle: { color: colors.ok } },
          { name: '预警', value: st.warn ?? 0, itemStyle: { color: colors.warn } },
          { name: '告警', value: st.crit ?? 0, itemStyle: { color: colors.crit } },
          { name: '离线', value: st.off ?? 0, itemStyle: { color: colors.off } },
        ],
      }],
    }
  }, [status.data])

  const heatOption = useMemo(() => {
    const items = heat.data?.items ?? []
    const lines = heat.data?.lines ?? []
    const vals = items.map((i) => i.value)
    const min = Math.min(...(vals.length ? vals : [0]))
    const max = Math.max(...(vals.length ? vals : [1]))
    return {
      grid: { left: 100, right: 60, top: 10, bottom: 30 },
      tooltip: { formatter: (p: { value?: [number, number, number] }) => `${lines[p.value?.[0] ?? 0]?.name}: ${p.value?.[2] ?? ''}℃` },
      xAxis: { type: 'category', data: Array.from({ length: 24 }, (_, h) => `${h}:00`), axisLabel: { fontSize: 9 } },
      yAxis: { type: 'category', data: lines.map((l) => l.name), axisLabel: { fontSize: 11 } },
      visualMap: {
        min, max, calculable: true, orient: 'horizontal', left: 'center', bottom: -8,
        inRange: { color: ['#0B7285', '#F0CE9B', '#B32248'] }, textStyle: { fontSize: 10 }, itemHeight: 60,
      },
      series: [{
        type: 'heatmap',
        data: items.map((i) => [lines.findIndex((l) => l.code === i.line), i.hour, i.value]),
        label: { show: false },
      }],
    }
  }, [heat.data])

  const powerOption = useMemo(() => {
    const items = power.data?.items ?? []
    return {
      grid: { left: 44, right: 16, top: 30, bottom: 24 },
      legend: { data: ['台数', '异常率%'], textStyle: { fontSize: 11 }, top: 0 },
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'category', data: items.map((i) => `${POWER_META[i.power]?.name ?? i.power}(${i.total})`), axisLabel: { fontSize: 11 } },
      yAxis: [
        { type: 'value', name: '台', axisLabel: { fontSize: 10 } },
        { type: 'value', name: '%', axisLabel: { fontSize: 10 }, max: 100 },
      ],
      series: [
        { name: '台数', type: 'bar', barWidth: 34, itemStyle: { color: colors.brand, borderRadius: 4 }, data: items.map((i) => i.total) },
        { name: '异常率%', type: 'line', yAxisIndex: 1, itemStyle: { color: colors.warn }, data: items.map((i) => i.abnormalRate ?? 0) },
      ],
    }
  }, [power.data])

  const weekOption = useMemo(() => {
    const items = week.data?.items ?? []
    return {
      grid: { left: 40, right: 16, top: 30, bottom: 24 },
      legend: { data: ['严重', '预警'], textStyle: { fontSize: 11 }, top: 0 },
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'category', data: items.map((i) => i.day) },
      yAxis: { type: 'value', minInterval: 1 },
      series: [
        { name: '严重', type: 'bar', stack: 'a', itemStyle: { color: colors.crit }, data: items.map((i) => i.crit), barWidth: 20 },
        { name: '预警', type: 'bar', stack: 'a', itemStyle: { color: colors.warn }, data: items.map((i) => i.warn) },
      ],
    }
  }, [week.data])

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div>
        <h1 style={{ fontSize: 16, fontWeight: 700 }}>对比分析</h1>
        <p style={{ fontSize: 12, color: '#667085' }}>快照与小时汇总聚合 · 每 60 秒刷新</p>
      </div>
      <div className="card">
        <div className="card-title">
          <h3>温度 × 负载 散点</h3>
          <Segmented size="small" value={mode} options={[
            { label: '相对阈值 %', value: 'threshold' }, { label: '绝对温度 ℃', value: 'absolute' },
          ]} onChange={(v) => setMode(v as 'threshold' | 'absolute')} />
        </div>
        <div style={{ fontSize: 11.5, color: '#667085', marginBottom: 4 }}>右下角（低温低载）为健康区；右上角需重点关注。点击点位可跳转单机详情（后续版本开放）。</div>
        <EChart option={scatterOption} height={320} />
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
        <div className="card">
          <div className="card-title"><h3>电机状态分布</h3></div>
          <EChart option={statusOption} height={220} />
        </div>
        <div className="card">
          <div className="card-title"><h3>功率类型对比</h3></div>
          <EChart option={powerOption} height={220} />
        </div>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1.4fr 1fr', gap: 12 }}>
        <div className="card">
          <div className="card-title"><h3>24 小时 × 产线 温度热力</h3></div>
          {heat.data ? <EChart option={heatOption} height={230 + (heat.data.lines.length - 4) * 28} /> : <Spin />}
        </div>
        <div className="card">
          <div className="card-title"><h3>近 7 天告警</h3><span className="sub">按级别堆叠</span></div>
          <EChart option={weekOption} height={230} />
        </div>
      </div>
    </div>
  )
}
