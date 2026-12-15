/* 电机台账：筛选芯片 + 表格（前两列固定、排序、状态徽标、快捷召测），URL 同步 */
import { useMemo } from 'react'
import { Input, Table, Segmented, Select, Tag, Tooltip, Empty } from 'antd'
import { useSearch } from '@tanstack/react-router'
import { useNavSearch, useNavHref } from '../app/router'
import type { ColumnsType } from 'antd/es/table'
import { StatusDot, OperatingTag } from '../components/bits'
import { useMotors, useZones, usePollMutation, type MotorFilter } from '../shared/api/hooks'
import { fmtDateTime, num, POWER_META } from '../shared/format'
import { colors } from '../styles/theme'
import type { MotorRow } from '../shared/api/types'

export default function MotorsPage() {
  const search = useSearch({ from: '/app/motors' })
  const nav = useNavSearch('/motors')
  const go = useNavHref()
  const zones = useZones()
  const filter: MotorFilter = {
    q: search.q, zone: search.zone, status: search.status, power: search.power,
    sort: search.sort, order: search.order, page: search.page, pageSize: 100,
  }
  const motors = useMotors(filter)
  const poll = usePollMutation()

  const set = (patch: Record<string, unknown>) => nav(patch)

  const statusChips = [
    { k: undefined, t: '全部' },
    { k: 'crit', t: '告警' },
    { k: 'warn', t: '预警' },
    { k: 'ok', t: '正常' },
    { k: 'off', t: '离线' },
  ]

  const columns: ColumnsType<MotorRow> = [
    {
      title: '编码', dataIndex: 'code', key: 'code', width: 82, fixed: 'left',
      sorter: true,
      render: (_, m) => (
        <a onClick={() => go(`/motors/${m.code}`)} style={{ fontWeight: 700 }}>{m.code}</a>
      ),
    },
    {
      title: '名称', dataIndex: 'name', key: 'name', width: 168, fixed: 'left',
      render: (_, m) => (
        <div style={{ minWidth: 0 }}>
          <div style={{ fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{m.name}</div>
          <div style={{ fontSize: 11.5, color: '#667085' }}>
            <i style={{ display: 'inline-block', width: 7, height: 7, borderRadius: 2, background: m.zoneColor, marginRight: 4 }} />
            {m.lineName} · {POWER_META[m.powerClass].name} {m.ratedKw}kW
          </div>
        </div>
      ),
    },
    { title: '状态', dataIndex: 'status', key: 'status', width: 86, sorter: true, render: (_, m) => <StatusDot status={m.status} /> },
    { title: '运行', dataIndex: 'operatingState', key: 'op', width: 70, render: (v) => <OperatingTag state={v} /> },
    {
      title: '温度 ℃', dataIndex: 'temp', key: 'temp', width: 92, align: 'right', sorter: true,
      render: (v, mv) => (
        <Tooltip title='温度上限见策略模板'>
          <span style={{ fontWeight: 600, color: mv.status === 'crit' ? colors.crit : mv.status === 'warn' ? colors.warn : undefined }}>{num(v)}</span>
        </Tooltip>
      ),
    },
    { title: '负载 %', dataIndex: 'loadPct', key: 'load', width: 78, align: 'right', sorter: true, render: (v) => num(v) },
    {
      title: '电流 A', dataIndex: 'avgCurrent', key: 'avgCurrent', width: 110, align: 'right', sorter: true,
      render: (_, m) => (
        <Tooltip title={`A ${num(m.currentA)} / B ${num(m.currentB)} / C ${num(m.currentC)}`}>
          <span style={{ fontVariantNumeric: 'tabular-nums' }}>{num(m.avgCurrent)}</span>
        </Tooltip>
      ),
    },
    {
      title: '不平衡 %', dataIndex: 'imbalancePct', key: 'imb', width: 84, align: 'right', sorter: true,
      render: (v) => <span style={{ color: (v ?? 0) > 10 ? colors.warn : undefined }}>{num(v)}</span>,
    },
    {
      title: '振动 mm/s', dataIndex: 'vibTotal', key: 'vib', width: 96, align: 'right', sorter: true,
      render: (v, mv) => (
        <Tooltip title={`X ${num(mv.vibX)} / Y ${num(mv.vibY)} / Z ${num(mv.vibZ)} · 总值 √(X²+Y²+Z²)`}>
          <span style={{ fontWeight: 600, color: (v ?? 0) > 4.5 ? colors.crit : (v ?? 0) > 3.8 ? colors.warn : undefined }}>{num(v, 2)}</span>
        </Tooltip>
      ),
    },
    { title: '负责人', dataIndex: 'ownerName', key: 'owner', width: 76 },
    { title: '区域', dataIndex: 'zoneName', key: 'zoneName', width: 110 },
    { title: '数据时间', dataIndex: 'slotAt', key: 'slotAt', width: 120, render: (v) => <span style={{ color: '#667085', fontSize: 12 }}>{fmtDateTime(v)}</span> },
    {
      title: '', key: 'act', width: 70,
      render: (_, m) => (
        <a style={{ fontSize: 12 }} onClick={() => poll.mutate(m.code)}>召测</a>
      ),
    },
  ]

  const zoneOptions = useMemo(() => (zones.data ?? []).map((z) => ({ label: z.name, value: z.code })), [zones.data])

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <h1 style={{ fontSize: 16, fontWeight: 700 }}>电机台账</h1>
          <p style={{ fontSize: 12, color: '#667085' }}>
            {motors.data?.total ?? '…'} 台 · 每 15 分钟采集 · 点击编码进单机详情
          </p>
        </div>
        <div style={{ flex: 1 }} />
        <Input.Search placeholder="编码 / 名称 / 位置" style={{ width: 220 }} allowClear
          defaultValue={search.q}
          onSearch={(v) => set({ q: v || undefined })} />
        <Select placeholder="区域" style={{ width: 130 }} allowClear value={search.zone}
          options={zoneOptions} onChange={(v) => set({ zone: v, page: 1 })} />
        <Select placeholder="功率" style={{ width: 110 }} allowClear value={search.power}
          options={[{ label: '大功率 H', value: 'H' }, { label: '中功率 M', value: 'M' }, { label: '小功率 L', value: 'L' }]}
          onChange={(v) => set({ power: v, page: 1 })} />
        <Segmented
          value={search.status ?? ''}
          options={statusChips.map((c) => ({ label: c.t, value: c.k ?? '' }))}
          onChange={(v) => set({ status: (v as string) || undefined, page: 1 })}
        />
      </div>

      <div className="card" style={{ padding: 0 }}>
        <Table<MotorRow>
          rowKey="code"
          size={useCompact() ? 'small' : 'middle'}
          loading={motors.isLoading}
          columns={columns}
          dataSource={motors.data?.items ?? []}
          scroll={{ x: 1180 }}
          sticky
          pagination={{
            current: search.page ?? 1, pageSize: 100, total: motors.data?.total ?? 0,
            showSizeChanger: false, showTotal: (t) => `共 ${t} 台`,
            onChange: (p) => set({ page: p }),
          }}
          onChange={(_p, _f, sorter: unknown) => {
            const s = sorter as { field?: string; order?: string }
            const fieldMap: Record<string, string> = { temp: 'temp', loadPct: 'load', avgCurrent: 'avg_current', vibTotal: 'vib', status: 'status', code: 'code' }
            if (s.order) set({ sort: fieldMap[String(s.field)] ?? 'code', order: s.order === 'descend' ? 'desc' : 'asc' })
            else set({ sort: 'code', order: 'asc' })
          }}
          rowClassName={(m) => (m.status === 'crit' ? 'row-crit' : '')}
          locale={{ emptyText: <Empty description="没有符合筛选的电机" /> }}
        />
      </div>
      {motors.isError && <Tag color="error">{(motors.error as Error).message}</Tag>}
    </div>
  )
}

function useCompact() {
  return localStorage.getItem('mp-compact') === '1'
}
