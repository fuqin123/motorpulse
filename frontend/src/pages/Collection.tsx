/* 采集健康：SLI 带 / 链路状态 / 周期记录 / 补采 / 传感器健康 / 失败明细 */
import { Table, Tag, Spin } from 'antd'
import { KpiCard } from '../components/bits'
import { EChart } from '../components/EChart'
import {
  useSli, useCycles, useGatewayStates, useRetries, useSensorHealth, useReadFailures, useChain,
} from '../shared/api/hooks'
import { fmtDateTime, fmtDuration, sinceNow, ERROR_TYPE_LABELS } from '../shared/format'
import { colors } from '../styles/theme'
import type { CycleRow } from '../shared/api/types'

const TAG_COLOR: Record<string, string> = { completed: 'success', late: 'warning', aborted: 'error', running: 'processing', pending: 'default', done: 'success', failed: 'error', expired: 'default' }

export default function CollectionPage() {
  const sli = useSli()
  const cycles = useCycles()
  const gateways = useGatewayStates()
  const retries = useRetries()
  const sensorHealth = useSensorHealth()
  const failures = useReadFailures()
  const chain = useChain()

  if (sli.isLoading) return <Spin style={{ display: 'block', margin: '80px auto' }} />
  const s = sli.data!

  const ganttOption = {
    grid: { left: 70, right: 20, top: 10, bottom: 24 },
    tooltip: {
      formatter: (p: { value: [number, number, number] }) => {
        const c = cycles.data?.find((x) => x.id === p.value[2])
        return c ? `${c.id} · ${c.status} · 耗时 ${fmtDuration(c.durationMs)} · 成功 ${c.okSensors}/${c.totalSensors}` : ''
      },
    },
    xAxis: { type: 'time', axisLabel: { fontSize: 10, formatter: 'HH:mm' } },
    yAxis: { type: 'category', data: cycles.data?.map((c) => `#${c.id}`) ?? [], axisLabel: { fontSize: 10 } },
    series: [{
      type: 'custom',
      renderItem: (_params: unknown, api: { value: (i: number) => number; coord: (v: [number, number]) => [number, number]; size: (v: [number, number]) => [number, number] }) => {
        const start = api.coord([api.value(0), api.value(1)]) as [number, number]
        const end = api.coord([api.value(3), api.value(1)]) as [number, number]
        const height = (api.size!([0, 1]) as [number, number])[1] * 0.5
        const cycle = cycles.data?.find((c) => c.id === api.value(2))
        const color = { completed: colors.ok, late: colors.warn, aborted: colors.crit, running: colors.brand }[cycle?.status ?? 'completed'] ?? colors.ok
        return {
          type: 'rect',
          shape: { x: start[0], y: start[1] - height / 2, width: Math.max(2, end[0] - start[0]), height },
          style: { fill: color },
        }
      },
      encode: { x: [0, 3], y: 1 },
      data: (cycles.data ?? []).map((c: CycleRow) => [
        new Date(c.startedAt).getTime(),
        0,
        c.id,
        new Date(c.finishedAt ?? Date.now()).getTime(),
      ]),
    }],
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div>
        <h1 style={{ fontSize: 16, fontWeight: 700 }}>采集健康</h1>
        <p style={{ fontSize: 12, color: '#667085' }}>
          collector {chain.data?.collectorOnline ? '在线' : '离线'} · 心跳 {sinceNow(chain.data?.lastHeartbeatAt)} ·
          飞书长连接 {chain.data?.feishuWsConnected ? '已连接' : 'mock 模式'} ·
          传感器 {chain.data?.sensorTotal ?? '—'} 个（正常 {chain.data?.sensorCounts?.ok ?? 0} / 降级 {chain.data?.sensorCounts?.degraded ?? 0} / 中断 {chain.data?.sensorCounts?.down ?? 0}）
        </p>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(6, 1fr)', gap: 12 }}>
        <KpiCard title="周期完成率" value={s.cycleRate != null ? `${s.cycleRate}` : '—'} unit="%" sub="目标 ≥ 99%" />
        <KpiCard title="传感器成功率" value={s.sensorSuccessRate != null ? `${s.sensorSuccessRate}` : '—'} unit="%" accent={s.sensorSuccessRate != null && s.sensorSuccessRate < 99.5 ? colors.warn : undefined} sub={`含补采 · 目标 ≥ 99.5%`} />
        <KpiCard title="主周期即时成功率" value={s.mainCycleSuccessRate != null ? `${s.mainCycleSuccessRate}` : '—'} unit="%" sub="不含补采" />
        <KpiCard title="新鲜度 p95" value={s.freshnessP95Sec != null ? `${Math.round(s.freshnessP95Sec / 60)}` : '—'} unit="分钟" sub="目标 ≤ 17 分钟" />
        <KpiCard title="补采恢复率" value={s.backfillRecoveryRate != null ? `${s.backfillRecoveryRate}` : '—'} unit="%" sub={`成功 ${s.retriesDone} / 失败 ${s.retriesFailed}`} />
        <KpiCard title="平均周期耗时" value={s.avgCycleDurationMs != null ? `${Math.round(s.avgCycleDurationMs / 1000)}` : '—'} unit="秒" sub={`预算 = 周期 × 0.6`} />
      </div>

      <div className="card">
        <div className="card-title"><h3>网关链路</h3><span className="sub">熔断状态 / 连续失败计数 / 最近成功时间</span></div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: 10 }}>
          {(gateways.data ?? []).map((g) => (
            <div key={g.code} style={{ border: '1px solid #EDF1F6', borderRadius: 10, padding: '10px 12px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <b>{g.code} {g.name.replace(g.code, '').trim() || ''}</b>
                {g.breakerOpen ? <Tag color="error">熔断中</Tag> : g.enabled ? <Tag color="success">在线</Tag> : <Tag>停用</Tag>}
              </div>
              <div style={{ fontSize: 12, color: '#667085' }}>{g.host}:{g.port} · {g.framer.toUpperCase()} 帧</div>
              <div style={{ fontSize: 12, color: '#667085' }}>
                最近成功 {sinceNow(g.lastOkAt)} · 连续失败 {g.consecutiveFailures}
              </div>
            </div>
          ))}
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1.2fr 1fr', gap: 12 }}>
        <div className="card">
          <div className="card-title"><h3>最近周期甘特</h3><span className="sub">绿=完成 · 黄=超预算 · 红=中止</span></div>
          <EChart option={ganttOption} height={Math.max(180, (cycles.data?.length ?? 10) * 14)} />
        </div>
        <div className="card">
          <div className="card-title"><h3>周期记录</h3><span className="sub">最近 40 个周期</span></div>
          <Table<CycleRow> size="small" rowKey="id" pagination={false}
            dataSource={(cycles.data ?? []).slice(0, 12)}
            columns={[
              { title: '#', dataIndex: 'id', width: 60 },
              { title: '槽位', dataIndex: 'slotAt', render: (v) => fmtDateTime(v) },
              { title: '耗时', dataIndex: 'durationMs', align: 'right', render: (v) => fmtDuration(v) },
              { title: '成功', key: 'ok', align: 'right', render: (_, c) => `${c.okSensors}/${c.totalSensors}` },
              { title: '状态', dataIndex: 'status', render: (v) => <Tag color={TAG_COLOR[v]}>{v}</Tag> },
            ]} />
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
        <div className="card">
          <div className="card-title"><h3>补采队列</h3><span className="sub">退避 1/3/9 分钟 · 最多 3 次 · 超过 2 个周期作废</span></div>
          <Table size="small" rowKey="id" pagination={false}
            dataSource={(retries.data ?? []).slice(0, 10)}
            locale={{ emptyText: <div style={{ color: '#0F7B52', padding: 12, textAlign: 'center' }}>没有待补采任务</div> }}
            columns={[
              { title: '传感器', dataIndex: 'sensorCode' },
              { title: '电机', dataIndex: 'motorCode', width: 80 },
              { title: '槽位', dataIndex: 'slotAt', width: 90, render: (v) => fmtDateTime(v) },
              { title: '次数', dataIndex: 'attempt', width: 60, align: 'right', render: (v) => `${v}/3` },
              { title: '下次', dataIndex: 'nextAttemptAt', width: 90, render: (v) => fmtDateTime(v) },
              { title: '状态', dataIndex: 'status', width: 70, render: (v) => <Tag color={TAG_COLOR[v]}>{v}</Tag> },
              { title: '错误', dataIndex: 'lastError', ellipsis: true },
            ]} />
        </div>
        <div className="card">
          <div className="card-title"><h3>传感器健康（最差优先）</h3><span className="sub">24h 成功率</span></div>
          <Table size="small" rowKey="sensorId" pagination={false}
            dataSource={(sensorHealth.data ?? []).slice(0, 10)}
            columns={[
              { title: '点位', dataIndex: 'sensorCode' },
              { title: '电机', dataIndex: 'motorCode', width: 70 },
              { title: '网关', dataIndex: 'gatewayCode', width: 70 },
              { title: '成功率', key: 'rate', width: 80, align: 'right', render: (_, r) => {
                const total = r.ok24h + r.fail24h
                const rate = total ? ((r.ok24h / total) * 100).toFixed(1) : '—'
                return <span style={{ color: total && r.ok24h / total < 0.95 ? colors.crit : undefined }}>{rate}%</span>
              } },
              { title: '错误', key: 'err', ellipsis: true, render: (_, r) => (r.lastErrorType ? `${ERROR_TYPE_LABELS[r.lastErrorType] ?? r.lastErrorType} ${r.lastErrorMsg ?? ''}` : '—') },
              { title: '最近成功', dataIndex: 'lastOkAt', width: 90, render: (v) => fmtDateTime(v) },
            ]} />
        </div>
      </div>

      <div className="card">
        <div className="card-title"><h3>读取失败明细</h3><span className="sub">只追加 · 保留 30 天</span></div>
        <Table size="small" rowKey="id" pagination={false}
          dataSource={(failures.data ?? []).slice(0, 12)}
          locale={{ emptyText: <div style={{ color: '#0F7B52', padding: 12, textAlign: 'center' }}>最近没有读取失败</div> }}
          columns={[
            { title: '时间', dataIndex: 'createdAt', width: 100, render: (v) => fmtDateTime(v) },
            { title: '周期', dataIndex: 'cycleId', width: 70 },
            { title: '点位', dataIndex: 'sensorCode' },
            { title: '电机', dataIndex: 'motorCode', width: 80 },
            { title: '类型', dataIndex: 'errorType', width: 100, render: (v) => <Tag>{ERROR_TYPE_LABELS[v] ?? v}</Tag> },
            { title: '信息', dataIndex: 'errorMsg', ellipsis: true },
          ]} />
      </div>
    </div>
  )
}
