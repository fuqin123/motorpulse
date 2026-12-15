/* 监测总览：KPI 带 / 区域健康 / 优先告警 / 规则分布 / 闭环漏斗 / 电机矩阵 / 全厂趋势 */
import { useMemo, useState } from 'react'
import { Segmented, Empty, Spin } from 'antd'
import { useNavHref } from '../app/router'
import { KpiCard, LevelTag, StatusBar } from '../components/bits'
import { EChart } from '../components/EChart'
import { useOverview, useTrend, useRuleDist, useLoop, useMotors } from '../shared/api/hooks'
import { fmtDateTime, num, ruleLabel, POWER_META, statusLabel } from '../shared/format'
import { colors } from '../styles/theme'

export default function OverviewPage() {
  const nav = useNavHref()
  const overview = useOverview()
  const trend = useTrend()
  const ruleDist = useRuleDist()
  const loop = useLoop()
  const allMotors = useMotors({ pageSize: 100 })
  const [powerFilter, setPowerFilter] = useState<string>('all')
  const zones = overview.data?.zoneHealth ?? []



  const trendOption = useMemo(() => {
    const items = trend.data?.items ?? []
    return {
      grid: { left: 44, right: 44, top: 30, bottom: 26 },
      legend: { data: ['平均温度', '平均负载', '平均振动'], textStyle: { fontSize: 11, color: '#41506B' }, top: 0 },
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'category', data: items.map((i) => i.hourAt.slice(11, 16)), axisLabel: { fontSize: 10, color: '#667085' } },
      yAxis: [
        { type: 'value', name: '℃', axisLabel: { fontSize: 10, color: '#667085' }, splitLine: { lineStyle: { color: '#EDF1F6' } } },
        { type: 'value', name: '% / mm/s', axisLabel: { fontSize: 10, color: '#667085' }, splitLine: { show: false } },
      ],
      series: [
        { name: '平均温度', type: 'line', smooth: true, data: items.map((i) => i.avgTemp), itemStyle: { color: colors.mTemp }, lineStyle: { width: 2 }, showSymbol: false },
        { name: '平均负载', type: 'line', yAxisIndex: 1, smooth: true, data: items.map((i) => i.avgLoad), itemStyle: { color: colors.mLoad }, lineStyle: { width: 1.5, type: 'dashed' }, showSymbol: false },
        { name: '平均振动', type: 'line', yAxisIndex: 1, smooth: true, data: items.map((i) => i.avgVib), itemStyle: { color: colors.mVib }, lineStyle: { width: 1.5 }, showSymbol: false },
      ],
    }
  }, [trend.data])

  const ruleOption = useMemo(() => {
    const items = ruleDist.data?.items ?? []
    const map: Record<string, { crit: number; warn: number }> = {}
    items.forEach((i) => {
      map[i.rule] = map[i.rule] ?? { crit: 0, warn: 0 }
      if (i.level === 'crit') map[i.rule].crit += i.count
      else map[i.rule].warn += i.count
    })
    const rules = Object.entries(map).sort((a, b) => b[1].crit + b[1].warn - (a[1].crit + a[1].warn)).slice(0, 7)
    return {
      grid: { left: 110, right: 24, top: 10, bottom: 24 },
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'value', axisLabel: { fontSize: 10, color: '#667085' } },
      yAxis: { type: 'category', data: rules.map(([r]) => ruleLabel(r)), axisLabel: { fontSize: 11, color: '#41506B' } },
      series: [
        { name: '严重', type: 'bar', stack: 'x', itemStyle: { color: colors.crit }, data: rules.map(([, v]) => v.crit), barWidth: 12 },
        { name: '预警', type: 'bar', stack: 'x', itemStyle: { color: colors.warn }, data: rules.map(([, v]) => v.warn) },
      ],
    }
  }, [ruleDist.data])

  const loopData = loop.data
  const loopOption = useMemo(() => ({
    tooltip: {},
    series: [
      {
        type: 'pie', radius: ['52%', '78%'], center: ['50%', '50%'],
        itemStyle: { borderRadius: 4 },
        label: { fontSize: 11, formatter: '{b}\n{c}' },
        data: [
          { name: '自动闭环', value: loopData?.autoClosed ?? 0, itemStyle: { color: colors.ok } },
          { name: '人工闭环', value: loopData?.manualClosed ?? 0, itemStyle: { color: colors.brand } },
          { name: '处理中', value: Math.max(0, (loopData?.triggered ?? 0) - (loopData?.autoClosed ?? 0) - (loopData?.manualClosed ?? 0)), itemStyle: { color: colors.warn } },
        ],
      },
    ],
  }), [loopData])

  const matrixRows = useMemo(() => {
    // 区域 × 功率类型状态聚合（前端聚合台账数据，100 行一次拉取）
    const byZonePower: Record<string, Record<string, { count: number; ok: number; warn: number; crit: number; off: number }>> = {}
    for (const m of allMotors.data?.items ?? []) {
      const z = (byZonePower[m.zoneCode] = byZonePower[m.zoneCode] ?? {})
      const p = (z[m.powerClass] = z[m.powerClass] ?? { count: 0, ok: 0, warn: 0, crit: 0, off: 0 })
      p.count++
      p[m.status]++
    }
    const rows: { key: string; zoneCode: string; zoneName: string; zoneColor: string; power: string; stats: { count: number; ok: number; warn: number; crit: number; off: number } }[] = []
    zones.forEach((z) => {
      ;['all', 'H', 'M', 'L'].forEach((p) => {
        const zps = byZonePower[z.code] ?? {}
        if (p === 'all') {
          const agg = { count: 0, ok: 0, warn: 0, crit: 0, off: 0 }
          Object.values(zps).forEach((v) => {
            agg.count += v.count; agg.ok += v.ok; agg.warn += v.warn; agg.crit += v.crit; agg.off += v.off
          })
          rows.push({ key: `${z.code}-${p}`, zoneCode: z.code, zoneName: z.name, zoneColor: z.color, power: p, stats: agg })
        } else if (zps[p]) {
          rows.push({ key: `${z.code}-${p}`, zoneCode: z.code, zoneName: z.name, zoneColor: z.color, power: p, stats: zps[p] })
        } else {
          rows.push({ key: `${z.code}-${p}`, zoneCode: z.code, zoneName: z.name, zoneColor: z.color, power: p, stats: { count: 0, ok: 0, warn: 0, crit: 0, off: 0 } })
        }
      })
    })
    return rows
  }, [allMotors.data, zones])

  if (overview.isLoading || !overview.data) return <Spin style={{ display: 'block', margin: '80px auto' }} />

  const kpi = overview.data.kpi

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div>
        <h1 style={{ fontSize: 16, fontWeight: 700 }}>监测总览</h1>
        <p style={{ fontSize: 12, color: '#667085' }}>
          {overview.data!.cycleNote} · 上轮 {fmtDateTime(overview.data!.lastSlotAt)} · collector {overview.data!.collector.collectorOnline ? '在线' : '离线'}
        </p>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(6, 1fr)', gap: 12 }}>
        <KpiCard title="在线 / 总数" value={`${kpi.online}`} sub={`/ ${kpi.total} 台`} />
        <KpiCard title="严重告警" value={kpi.crit} accent={kpi.crit ? colors.crit : colors.ok} sub={`未闭环 ${kpi.openAlarms} 条`} />
        <KpiCard title="预警" value={kpi.warn} accent={kpi.warn ? colors.warn : undefined} sub="含确认中" />
        <KpiCard title="离线" value={kpi.off} accent={kpi.off ? colors.off : colors.ok} sub="连续 2 周期无数据" />
        <KpiCard title="平均温度" value={num(kpi.avgTemp)} unit="℃" sub="全厂在线电机" />
        <KpiCard title="平均负载" value={num(kpi.avgLoad)} unit="%" sub="平均电流 / 额定" />
      </div>

      <div className="card">
        <div className="card-title">
          <h3>区域与产线健康</h3>
          <span className="sub">状态条 = 正常 / 预警 / 告警 / 离线</span>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: 10 }}>
          {zones.map((z) => (
            <div key={z.code} style={{ border: '1px solid #EDF1F6', borderRadius: 10, padding: '10px 12px', cursor: 'pointer' }}
              onClick={() => nav(`/motors?zone=${z.code}`)}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                <span style={{ fontWeight: 700, fontSize: 13 }}>
                  <i style={{ display: 'inline-block', width: 8, height: 8, borderRadius: 2, background: z.color, marginRight: 6 }} />
                  {z.name}
                </span>
                <span style={{ color: '#667085', fontSize: 12 }}>{z.count} 台 · 均 {num(z.avgTemp)}℃ / 载 {num(z.avgLoad)}%</span>
              </div>
              <StatusBar counts={{ ok: z.ok, warn: z.warn, crit: z.crit, off: z.off }} total={z.count} />
              <div style={{ marginTop: 8, display: 'flex', flexDirection: 'column', gap: 4 }}>
                {z.lines.map((l) => (
                  <div key={l.code} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12 }}>
                    <span style={{ width: 88, color: '#41506B', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{l.name}</span>
                    <div style={{ flex: 1, display: 'flex', borderRadius: 4, overflow: 'hidden', gap: 1 }}>
                      {Object.entries(l.statusCounts).map(([k, v]) => v > 0 && (
                        <i key={k} title={statusLabel(k)} style={{ width: `${(v / l.count) * 100}%`, height: 4, background: { ok: colors.ok, warn: colors.warn, crit: colors.crit, off: colors.off }[k], display: 'inline-block' }} />
                      ))}
                    </div>
                    <span style={{ color: '#667085', width: 34, textAlign: 'right' }}>{l.count}</span>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1.2fr 1fr 0.8fr', gap: 12 }}>
        <div className="card">
          <div className="card-title">
            <h3>优先处理</h3>
            <a style={{ fontSize: 12 }} onClick={() => nav('/alarms')}>全部告警 →</a>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {(overview.data!.priorityAlarms ?? []).map((a) => (
              <div key={a.id} onClick={() => nav(`/alarms?alarm=${a.id}`)}
                style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '8px 10px', border: '1px solid #EDF1F6', borderRadius: 8, cursor: 'pointer' }}>
                <LevelTag level={a.level} />
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontWeight: 600, fontSize: 12.5, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {a.motorCode} {a.motorName}
                  </div>
                  <div style={{ fontSize: 11.5, color: '#667085' }}>{a.title} · {ruleLabel(a.ruleType)} · {fmtDateTime(a.triggeredAt)}</div>
                </div>
                <span style={{ fontSize: 11.5, color: '#667085' }}>{a.ownerName}</span>
              </div>
            ))}
            {!overview.data!.priorityAlarms?.length && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无未闭环告警" />}
          </div>
        </div>
        <div className="card">
          <div className="card-title"><h3>近 7 天规则分布</h3></div>
          <EChart option={ruleOption} height={200} />
        </div>
        <div className="card">
          <div className="card-title"><h3>闭环漏斗（7 天）</h3></div>
          <EChart option={loopOption} height={180} />
          <div style={{ fontSize: 12, color: '#667085', textAlign: 'center' }}>
            触发 {loopData?.triggered ?? 0} · 认领 {loopData?.acked ?? 0}
          </div>
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
        <div className="card">
          <div className="card-title"><h3>电机矩阵</h3>
            <Segmented size="small" value={powerFilter} options={[{ label: '全部', value: 'all' }, { label: '大功率', value: 'H' }, { label: '中功率', value: 'M' }, { label: '小功率', value: 'L' }]} onChange={(v) => setPowerFilter(v as string)} />
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 8 }}>
            {matrixRows.filter((r) => powerFilter === 'all' || r.power === powerFilter).map((r) => (
              <div key={r.key} style={{ border: '1px solid #EDF1F6', borderRadius: 8, padding: '6px 10px', cursor: 'pointer' }}
                onClick={() => nav(`/motors?zone=${r.zoneCode}${r.power !== 'all' ? `&power=${r.power}` : ''}`)}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12 }}>
                  <span style={{ fontWeight: 600 }}>
                    <i style={{ display: 'inline-block', width: 7, height: 7, borderRadius: 2, background: r.zoneColor, marginRight: 5 }} />
                    {r.zoneName}{r.power !== 'all' && ` · ${POWER_META[r.power].name}`}
                  </span>
                  <span style={{ color: '#667085' }}>{r.stats.count} 台</span>
                </div>
                <StatusBar counts={{ ok: r.stats.ok, warn: r.stats.warn, crit: r.stats.crit, off: r.stats.off }} total={r.stats.count} />
              </div>
            ))}
          </div>
          <div style={{ fontSize: 11, color: '#667085', marginTop: 8 }}>
            点击区域进入台账；功率筛选查看分类分布。矩阵格 = 区域 × 功率类型。
          </div>
        </div>
        <div className="card">
          <div className="card-title"><h3>全厂 24 小时趋势</h3><span className="sub">温度（左轴）· 负载 / 振动（右轴）</span></div>
          <EChart option={trendOption} height={230} />
        </div>
      </div>
    </div>
  )
}
