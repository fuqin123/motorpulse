/* 单机详情：头卡（状态/运行/关注/召测/导出）+ 指标 + 趋势图（阈值线/告警标记）+ 三相 + 传感器 + 同产线 + 策略 + 告警记录 */
import { useMemo } from 'react'
import { Button, Segmented, Space, Spin, Table, Tooltip, App } from 'antd'
import { StarFilled, StarOutlined, ArrowLeftOutlined, ThunderboltOutlined } from '@ant-design/icons'
import { useParams, useSearch } from '@tanstack/react-router'
import { useNavHref } from '../app/router'
import { MetricRow, StatusDot, OperatingTag, LevelTag } from '../components/bits'
import { EChart } from '../components/EChart'
import {
  useMotor, useMotorSeries, useSiblings, useMotorPolicy, useAlarms, useFollowMutation, usePollMutation,
} from '../shared/api/hooks'
import { fmtDateTime, num, ruleLabel, statusLabel, POWER_META } from '../shared/format'
import { colors } from '../styles/theme'

export default function MotorDetailPage() {
  const { code } = useParams({ from: '/app/motors/$code' })
  const search = useSearch({ from: '/app/motors/$code' })
  const metric = search.metric ?? 'temp'
  const range = search.range ?? '24h'
  const nav = useNavHref()
  const { message } = App.useApp()
  const motor = useMotor(code)
  const siblings = useSiblings(code)
  const policy = useMotorPolicy(code)
  const alarms = useAlarms({ motor: code, status: 'open', pageSize: 20 })
  const follow = useFollowMutation()
  const poll = usePollMutation()

  const m = motor.data
  const series = useMotorSeries(code, metric, range, search.date)

  const metricMeta = useMemo(() => ({
    temp: { label: '温度 ℃', color: colors.mTemp },
    current: { label: '平均电流 A', color: colors.mAmp },
    vib: { label: '振动 mm/s', color: colors.mVib },
    load: { label: '负载 %', color: colors.mLoad },
  }[metric] ?? { label: '', color: colors.brand }), [metric])

  const seriesOption = useMemo(() => {
    const items = series.data?.items ?? []
    if (metric === 'vib') {
      return {
        grid: { left: 44, right: 16, top: 26, bottom: 24 },
        legend: { data: ['总值', 'X', 'Y', 'Z'], textStyle: { fontSize: 11 }, top: 0 },
        tooltip: { trigger: 'axis' },
        xAxis: { type: 'category', data: items.map((i) => i.t), axisLabel: { fontSize: 10, color: '#667085' } },
        yAxis: { type: 'value', axisLabel: { fontSize: 10, color: '#667085' }, splitLine: { lineStyle: { color: '#EDF1F6' } } },
        series: [
          { name: '总值', type: 'line', data: items.map((i) => i.v), itemStyle: { color: colors.mVib }, lineStyle: { width: 2 }, showSymbol: false },
          { name: 'X', type: 'line', data: items.map((i) => i.x), itemStyle: { color: '#94A3B8' }, lineStyle: { width: 1 }, showSymbol: false },
          { name: 'Y', type: 'line', data: items.map((i) => i.y), itemStyle: { color: '#C4B5FD' }, lineStyle: { width: 1 }, showSymbol: false },
          { name: 'Z', type: 'line', data: items.map((i) => i.z), itemStyle: { color: '#7C3AED' }, lineStyle: { width: 1 }, showSymbol: false },
        ],
      }
    }
    return {
      grid: { left: 44, right: 16, top: 26, bottom: 24 },
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'category', data: items.map((i) => i.t), axisLabel: { fontSize: 10, color: '#667085' } },
      yAxis: { type: 'value', scale: true, axisLabel: { fontSize: 10, color: '#667085' }, splitLine: { lineStyle: { color: '#EDF1F6' } } },
      series: [
        {
          name: metricMeta.label, type: 'line', data: items.map((i) => i.v),
          itemStyle: { color: metricMeta.color }, lineStyle: { width: 2 }, showSymbol: false,
          ...(metric === 'temp' && m ? {
            markLine: {
              silent: true, symbol: 'none', label: { fontSize: 10 },
              data: [
                { yAxis: policy.data?.effective.tempLimit ?? 85, lineStyle: { color: colors.crit, type: 'dashed' }, label: { formatter: `上限 ${policy.data?.effective.tempLimit ?? 85}` } },
                { yAxis: (policy.data?.effective.tempLimit ?? 85) - (policy.data?.effective.tempWarnMargin ?? 6), lineStyle: { color: colors.warn, type: 'dashed' }, label: { formatter: '预警' } },
              ],
            },
          } : {}),
        },
        ...(items.some((i) => i.c != null) ? [
          { name: 'A相', type: 'line', data: items.map((i) => i.a), itemStyle: { color: '#F59E0B' }, lineStyle: { width: 1, opacity: 0.7 }, showSymbol: false },
          { name: 'B相', type: 'line', data: items.map((i) => i.b), itemStyle: { color: '#10B981' }, lineStyle: { width: 1, opacity: 0.7 }, showSymbol: false },
          { name: 'C相', type: 'line', data: items.map((i) => i.c), itemStyle: { color: '#3B82F6' }, lineStyle: { width: 1, opacity: 0.7 }, showSymbol: false },
        ] : []),
      ],
    }
  }, [series.data, metric, metricMeta, policy.data, m])

  const siblingOption = useMemo(() => {
    const items = siblings.data?.items ?? []
    return {
      grid: { left: 44, right: 16, top: 26, bottom: 40 },
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'category', data: items.map((i) => i.code), axisLabel: { fontSize: 9, rotate: 40, color: '#667085' } },
      yAxis: { type: 'value', name: '℃', axisLabel: { fontSize: 10, color: '#667085' }, splitLine: { lineStyle: { color: '#EDF1F6' } } },
      series: [
        {
          type: 'scatter', symbolSize: 12, data: items.map((i) => ({
            value: i.temp,
            itemStyle: { color: { ok: colors.ok, warn: colors.warn, crit: colors.crit, off: colors.off }[i.status] },
          })),
        },
      ],
    }
  }, [siblings.data])

  if (motor.isLoading || !m) return <Spin style={{ display: 'block', margin: '80px auto' }} />

  const latest = m.latest

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
        <Button icon={<ArrowLeftOutlined />} type="text" onClick={() => nav('/motors')} />
        <div>
          <h1 style={{ fontSize: 16, fontWeight: 700 }}>
            {m.code} · {m.name}
            <span style={{ marginLeft: 10, fontWeight: 400 }}><StatusDot status={m.status} /></span>
            <span style={{ marginLeft: 8 }}><OperatingTag state={m.operatingState} /></span>
          </h1>
          <p style={{ fontSize: 12, color: '#667085' }}>
            {m.zoneName} · {m.lineName} · {POWER_META[m.powerClass].name} {m.ratedKw}kW / {m.ratedVolt}V / 额定 {num(m.ratedCurrentA)}A ·
            负责 {m.ownerName} · 数据时间 {fmtDateTime(m.slotAt)}
          </p>
        </div>
        <div style={{ flex: 1 }} />
        <Space>
          {m.followed
            ? <Button icon={<StarFilled style={{ color: '#A85A05' }} />} onClick={() => follow.unfollow.mutate(m.code)}>已关注</Button>
            : <Button icon={<StarOutlined />} onClick={() => follow.follow.mutate(m.code)}>关注</Button>}
          <Button icon={<ThunderboltOutlined />} loading={poll.isPending} onClick={() => poll.mutate(m.code)}>立即召测</Button>
        </Space>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(6, 1fr)', gap: 12 }}>
        <div className="card">
          <MetricRow label="温度" value={latest.temp} unit="℃" />
          <MetricRow label="阈值" value={policy.data ? `${policy.data.effective.tempLimit} ℃` : '—'} />
          <MetricRow label="预警余量" value={policy.data?.effective.tempWarnMargin ?? '—'} unit="℃" />
        </div>
        <div className="card">
          <MetricRow label="平均电流" value={latest.avgCurrent} unit="A" />
          <MetricRow label="负载率" value={latest.loadPct} unit="%" />
          <MetricRow label="额定电流" value={m.ratedCurrentA} unit="A" />
        </div>
        <div className="card">
          <MetricRow label="A 相" value={latest.currentA} unit="A" />
          <MetricRow label="B 相" value={latest.currentB} unit="A" />
          <MetricRow label="C 相" value={latest.currentC} unit="A" />
        </div>
        <div className="card">
          <MetricRow label="三相不平衡" value={latest.imbalancePct} unit="%" />
          <MetricRow label="限值" value={policy.data?.effective.imbalanceLimitPct ?? '—'} unit="%" />
        </div>
        <div className="card">
          <MetricRow label="振动总值" value={latest.vibTotal} unit="mm/s" />
          <MetricRow label="限值" value={policy.data?.effective.vibLimit ?? '—'} unit="mm/s" />
          <MetricRow label="X / Y / Z" value={`${num(latest.vibX, 2)} / ${num(latest.vibY, 2)} / ${num(latest.vibZ, 2)}`} />
        </div>
        <div className="card">
          <MetricRow label="传感器" value={`${m.sensors.length} 个`} />
          <MetricRow label="数据质量" value={latest.quality === 0 ? '完整' : '部分缺失'} />
          <MetricRow label="变频器" value={m.vfdModel} />
        </div>
      </div>

      <div className="card">
        <div className="card-title">
          <h3>趋势 · {metricMeta.label}</h3>
          <Space>
            <Segmented size="small" value={metric} options={[
              { label: '温度', value: 'temp' }, { label: '电流', value: 'current' },
              { label: '振动', value: 'vib' }, { label: '负载', value: 'load' },
            ]} onChange={(v) => nav(`/motors/${code}?metric=${v}&range=${range}`)} />
            <Segmented size="small" value={range} options={[
              { label: '24 小时', value: '24h' }, { label: '7 天', value: '7d' }, { label: '30 天', value: '30d' },
            ]} onChange={(v) => nav(`/motors/${code}?metric=${metric}&range=${v}`)} />
          </Space>
        </div>
        <EChart option={seriesOption} height={280} />
        <div style={{ fontSize: 11.5, color: '#667085' }}>
          数据缺失败时段显示断点而不是 0；补采回填数据带标记。历史回看可用 URL 参数 date=YYYY-MM-DD。
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
        <div className="card">
          <div className="card-title"><h3>同产线对比（温度）</h3><span className="sub">颜色 = 电机状态</span></div>
          <EChart option={siblingOption} height={230} onClick={(p) => {
            const c = String(p.name ?? '')
            if (c) nav(`/motors/${c}`)
          }} />
          <Table
            size="small" rowKey="code" pagination={false}
            dataSource={(siblings.data?.items ?? []).slice(0, 6)}
            columns={[
              { title: '排名', dataIndex: 'rank', width: 50 },
              { title: '编码', dataIndex: 'code', width: 72, render: (v) => <a onClick={() => nav(`/motors/${v}`)}>{v}</a> },
              { title: '名称', dataIndex: 'name', ellipsis: true },
              { title: '温度', dataIndex: 'temp', align: 'right', width: 70, render: (v) => num(v) },
              { title: '负载', dataIndex: 'loadPct', align: 'right', width: 70, render: (v) => num(v) },
              { title: '状态', dataIndex: 'status', width: 60, render: (v) => statusLabel(v) },
            ]}
          />
        </div>
        <div className="card">
          <div className="card-title">
            <h3>未闭环告警</h3>
            <a style={{ fontSize: 12 }} onClick={() => nav(`/alarms?motor=${m.code}`)}>在告警中心查看 →</a>
          </div>
          {(alarms.data?.items ?? []).length === 0 && <div style={{ color: '#667085', padding: 20, textAlign: 'center' }}>无未闭环告警</div>}
          {(alarms.data?.items ?? []).map((a) => (
            <div key={a.id} onClick={() => nav(`/alarms?alarm=${a.id}`)}
              style={{ display: 'flex', gap: 10, padding: '8px 6px', borderBottom: '1px dashed #EDF1F6', cursor: 'pointer' }}>
              <LevelTag level={a.level} />
              <div style={{ flex: 1 }}>
                <div style={{ fontWeight: 600, fontSize: 12.5 }}>{a.title} · {ruleLabel(a.ruleType)}</div>
                <div style={{ fontSize: 11.5, color: '#667085' }}>
                  {a.valueText ?? '—'} / {a.limitText ?? '—'} · 连续 {a.breachCount} 次 · {fmtDateTime(a.triggeredAt)}
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="card">
        <div className="card-title"><h3>传感器点位（Modbus）</h3>
          <span className="sub">从站 + 寄存器块为最小读取单元，由 collector 每周期块读</span>
        </div>
        <Table size="small" rowKey="code" pagination={false} dataSource={m.sensors}
          columns={[
            { title: '编码', dataIndex: 'code', width: 110 },
            { title: '类型', dataIndex: 'kind', width: 100, render: (k) => ({ temperature: '温度', current: '三相电流', vibration: '三轴振动' }[k as string] ?? k) },
            { title: '名称', dataIndex: 'name', width: 100 },
            { title: '从站', dataIndex: 'slaveId', width: 60, align: 'right' },
            { title: '寄存器', width: 120, render: (_, s) => `0x${s.registerAddress.toString(16).padStart(4, '0')} 起 ${s.registerCount} 个` },
            { title: '倍率', dataIndex: 'scale', width: 60, align: 'right' },
            { title: '单位', dataIndex: 'unit', width: 60 },
            {
              title: '召测', key: 'poll', width: 70,
              render: (_, s) => (
                <Tooltip title="立即读取该传感器">
                  <a onClick={async () => {
                    const { post } = await import('../shared/api/client')
                    const r = await post<{ status: string }>(`/api/v1/sensors/${s.id}/poll`)
                    message.info(r.status === 'done' ? '召测完成' : '召测超时，请稍后查看命令记录')
                  }}>读取</a>
                </Tooltip>
              ),
            },
          ]}
        />
        {policy.data && (
          <div style={{ marginTop: 10, fontSize: 12, color: '#667085' }}>
            生效策略：模板「{policy.data.template?.name ?? '默认'}」（来源：{policy.data.source === 'motor' ? '电机指定' : policy.data.source === 'line' ? '产线继承' : policy.data.source === 'zone' ? '区域继承' : '默认模板'}）
            {Object.keys(policy.data.override).length > 0 && `；单机覆盖：${Object.entries(policy.data.override).map(([k, v]) => `${k}=${v}`).join('、')}`}
          </div>
        )}
      </div>
    </div>
  )
}
