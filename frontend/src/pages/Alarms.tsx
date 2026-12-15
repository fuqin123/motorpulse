/* 告警中心：筛选 + 列表 + 右侧详情抽屉（时间线 / 认领 / 闭环 / 转派）+ 近期闭环 */
import { useMemo } from 'react'
import { Button, Table, Segmented, Input, Drawer, Timeline, Form, Select, Empty, Tag, App, Space } from 'antd'
import { useSearch } from '@tanstack/react-router'
import { useNavSearch } from '../app/router'
import type { ReactNode } from 'react'
import { LevelTag } from '../components/bits'
import { useAlarms, useAlarmDetail, useAlarmSummary, useClosedRecent, useAlarmActions, useUsers, useMe, useLoop } from '../shared/api/hooks'
import { fmtDateTime, fmtFull, sinceNow, ruleLabel, ERROR_TYPE_LABELS } from '../shared/format'
import type { AlarmRow } from '../shared/api/types'

const ALARM_STATUS_TAG: Record<string, ReactNode> = {
  pending: <Tag color="warning">待处理</Tag>,
  acknowledged: <Tag color="processing">处理中</Tag>,
  closed: <Tag>已闭环</Tag>,
}

export default function AlarmsPage() {
  const search = useSearch({ from: '/app/alarms' })
  const nav = useNavSearch('/alarms')
  const me = useMe()
  const summary = useAlarmSummary()
  const loop = useLoop()
  const alarms = useAlarms({
    status: search.status, level: search.level, category: search.category,
    mine: search.mine, q: search.q, page: search.page, pageSize: 20,
  })
  const closed = useClosedRecent()
  const detail = useAlarmDetail(search.alarm)
  const users = useUsers()
  const actions = useAlarmActions()

  const set = (patch: Record<string, unknown>) => nav(patch)

  const canAct = me.data && (me.data.role === 'admin' || me.data.role === 'engineer')

  const columns: ColumnsTypeOf<AlarmRow> = [
    { title: '编号', dataIndex: 'code', width: 84, render: (v, a) => <a onClick={() => set({ alarm: a.id })}>{v}</a> },
    { title: '级别', dataIndex: 'level', width: 68, render: (v) => <LevelTag level={v} /> },
    {
      title: '类别', dataIndex: 'category', width: 92,
      render: (v) => v === 'link' ? <Tag color="purple">链路</Tag> : <Tag color="geekblue">电机状态</Tag>,
    },
    {
      title: '对象', key: 'obj', width: 180, ellipsis: true,
      render: (_, a) => a.motorCode ? `${a.motorCode} ${a.motorName ?? ''}` : (a.gatewayCode ? `网关 ${a.gatewayCode}` : (a.sensorCode ?? '—')),
    },
    { title: '规则', key: 'rule', width: 120, render: (_, a) => ruleLabel(a.ruleType) },
    {
      title: '实测 / 阈值', key: 'val', width: 150,
      render: (_, a) => <span className="num">{a.valueText ?? '—'} <span style={{ color: '#667085' }}>/ {a.limitText ?? '—'}</span></span>,
    },
    { title: '状态', dataIndex: 'status', width: 84, render: (v: string) => ALARM_STATUS_TAG[v] ?? v },
    { title: '触发', dataIndex: 'triggeredAt', width: 92, render: (v) => <span style={{ color: '#667085', fontSize: 12 }}>{fmtDateTime(v)}</span> },
    { title: '持续', key: 'dur', width: 84, render: (_, a) => <span style={{ color: '#667085', fontSize: 12 }}>{sinceNow(a.triggeredAt)}</span> },
    { title: '负责人', key: 'owner', width: 90, render: (_, a) => a.assignedToName ?? a.ownerName ?? '—' },
    {
      title: '', key: 'act', width: 120,
      render: (_, a) => a.status !== 'closed' && canAct && (
        <Space size={4}>
          {a.status === 'pending' && <Button size="small" type="primary" onClick={() => actions.ack.mutate(a.id)}>认领</Button>}
          <Button size="small" onClick={() => set({ alarm: a.id })}>闭环</Button>
        </Space>
      ),
    },
  ]

  const timelineItems = useMemo(() => {
    const EV_META: Record<string, { color: string }> = {
      triggered: { color: '#B32248' }, confirmed: { color: '#A85A05' }, notified: { color: '#0B7285' },
      acked: { color: '#0B7285' }, escalated: { color: '#A85A05' }, recovered: { color: '#0F7B52' },
      rebreached: { color: '#B32248' }, reassigned: { color: '#0B7285' }, closed: { color: '#0F7B52' },
    }
    const EVENT_LABEL: Record<string, string> = {
      triggered: '触发', confirmed: '确认（达到次数）', notified: '通知已发送', acked: '已认领',
      escalated: '升级', recovered: '数值恢复', rebreached: '再次越限', reassigned: '转派', closed: '闭环',
    }
    return (detail.data?.timeline ?? []).map((t) => ({
      key: String(t.at) + t.event,
      color: EV_META[t.event]?.color ?? '#667085',
      children: (
        <div style={{ fontSize: 12 }}>
          <b>{EVENT_LABEL[t.event] ?? t.event}</b>
          <span style={{ color: '#667085' }}> · {t.actor} · {fmtFull(t.at)}</span>
          {t.detail && <div style={{ color: '#667085' }}>{JSON.stringify(t.detail)}</div>}
        </div>
      ),
    }))
  }, [detail.data])

  const alarm = detail.data

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <h1 style={{ fontSize: 16, fontWeight: 700 }}>告警中心</h1>
          <p style={{ fontSize: 12, color: '#667085' }}>
            未闭环 <b style={{ color: '#B32248' }}>{summary.data?.crit ?? 0}</b> 严重 ·
            <b style={{ color: '#A85A05' }}> {summary.data?.warn ?? 0}</b> 预警 · 7 天闭环 {loop.data?.triggered ?? 0} 单（自动 {(loop.data?.autoClosed ?? 0) + 0}）
          </p>
        </div>
        <div style={{ flex: 1 }} />
        <Input.Search placeholder="编号 / 标题 / 描述" style={{ width: 200 }} allowClear
          onSearch={(v) => set({ q: v || undefined, page: 1 })} />
        <Segmented value={search.status ?? 'open'} options={[
          { label: '未闭环', value: 'open' }, { label: '待处理', value: 'pending' },
          { label: '处理中', value: 'acknowledged' }, { label: '已闭环', value: 'closed' },
        ]} onChange={(v) => set({ status: v, alarm: undefined, page: 1 })} />
        <Segmented value={search.level ?? ''} options={[
          { label: '全部级别', value: '' }, { label: '严重', value: 'crit' }, { label: '预警', value: 'warn' },
        ]} onChange={(v) => set({ level: (v as string) || undefined, page: 1 })} />
        <Segmented value={search.mine ? '1' : '0'} options={[
          { label: '全部', value: '0' }, { label: '我的', value: '1' },
        ]} onChange={(v) => set({ mine: v === '1', page: 1 })} />
      </div>

      <div className="card" style={{ padding: 0 }}>
        <Table<AlarmRow>
          rowKey="id" size="middle" sticky
          loading={alarms.isLoading}
          columns={columns}
          dataSource={alarms.data?.items ?? []}
          scroll={{ x: 1120 }}
          pagination={{
            current: search.page ?? 1, pageSize: 20, total: alarms.data?.total ?? 0,
            showSizeChanger: false, onChange: (p) => set({ page: p }), showTotal: (t) => `共 ${t} 条`,
          }}
          onRow={(a) => ({ onClick: () => set({ alarm: a.id }), style: { cursor: 'pointer' } })}
          locale={{ emptyText: <Empty description="没有符合条件的告警" /> }}
        />
      </div>

      <div className="card">
        <div className="card-title"><h3>近期已闭环（7 天）</h3><span className="sub">链路类恢复自动闭环；严重告警需人工填写措施</span></div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))', gap: 8 }}>
          {(closed.data ?? []).slice(0, 8).map((c) => (
            <div key={c.code} style={{ border: '1px solid #EDF1F6', borderRadius: 8, padding: '6px 10px', fontSize: 12 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <b>{c.code} {c.motorCode ?? ''}</b>
                <LevelTag level={c.level} />
              </div>
              <div style={{ color: '#667085' }}>{c.title} · {ruleLabel(c.ruleType)}</div>
              <div style={{ color: '#667085' }}>
                {c.closedAt && `${fmtDateTime(c.closedAt)} · ${c.closeReason === 'manual' ? `人工（${c.closedByName}）` : '系统自动'} · ${c.durationMin ?? '—'} 分钟`}
              </div>
            </div>
          ))}
          {!closed.data?.length && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="近期无闭环记录" />}
        </div>
      </div>

      <Drawer
        open={!!search.alarm}
        size="large"
        onClose={() => set({ alarm: undefined })}
        title={alarm && (
          <Space direction="vertical" size={0}>
            <span>{alarm.code} · <LevelTag level={alarm.level} /> {alarm.title}</span>
            <span style={{ fontSize: 12, color: '#667085', fontWeight: 400 }}>
              {alarm.motorCode ? `${alarm.motorCode} ${alarm.motorName}` : alarm.gatewayCode ? `网关 ${alarm.gatewayCode}` : alarm.sensorCode} ·
              {alarm.category === 'link' ? ' 链路类' : ' 电机状态类'} · 连续确认 {alarm.breachCount} 次 · 触发 {fmtFull(alarm.triggeredAt)}
            </span>
          </Space>
        )}
        footer={
          alarm && alarm.status !== 'closed' && canAct && (
            <CloseForm
              alarmId={alarm.id}
              status={alarm.status}
              onAck={() => actions.ack.mutate(alarm.id)}
              onClose={(resolution) => actions.close.mutate({ id: alarm.id, resolution })}
              assignees={(users.data ?? []).map((u) => ({ label: u.displayName, value: u.id }))}
              onReassign={(uid) => actions.reassign.mutate({ id: alarm.id, targetUserId: uid })}
              busy={actions.ack.isPending || actions.close.isPending}
            />
          )
        }
      >
        {alarm && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div className="card" style={{ background: '#F7F9FC' }}>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 4, fontSize: 12.5 }}>
                <div><span style={{ color: '#667085' }}>实测值：</span><b className="num">{alarm.valueText ?? '—'}</b></div>
                <div><span style={{ color: '#667085' }}>阈值：</span>{alarm.limitText ?? '—'}</div>
                <div><span style={{ color: '#667085' }}>规则：</span>{ruleLabel(alarm.ruleType)}</div>
                <div><span style={{ color: '#667085' }}>状态：</span>{{ pending: '待处理', acknowledged: '处理中', closed: '已闭环' }[alarm.status]}</div>
                {alarm.recoveryAt && <div><span style={{ color: '#667085' }}>恢复：</span>{fmtFull(alarm.recoveryAt)}</div>}
                {alarm.ackedAt && <div><span style={{ color: '#667085' }}>认领：</span>{alarm.ackedByName} · {fmtFull(alarm.ackedAt)}</div>}
                {alarm.closedAt && <div><span style={{ color: '#667085' }}>闭环：</span>{fmtFull(alarm.closedAt)}（{alarm.closeReason === 'manual' ? '人工' : '系统自动'}）</div>}
                {alarm.escalationLevel > 1 && <div><span style={{ color: '#667085' }}>升级：</span>第 {alarm.escalationLevel} 级</div>}
              </div>
            </div>
            <div>
              <div style={{ fontWeight: 700, marginBottom: 4 }}>描述</div>
              <div style={{ fontSize: 12.5 }}>{alarm.description}</div>
            </div>
            <div>
              <div style={{ fontWeight: 700, marginBottom: 4 }}>处置建议</div>
              <div style={{ fontSize: 12.5, color: '#41506B' }}>{alarm.advice}</div>
            </div>
            {alarm.resolution && (
              <div>
                <div style={{ fontWeight: 700, marginBottom: 4 }}>处理措施</div>
                <div style={{ fontSize: 12.5 }}>{alarm.resolution}</div>
              </div>
            )}
            <div>
              <div style={{ fontWeight: 700, marginBottom: 10 }}>时间线</div>
              <Timeline items={timelineItems} />
            </div>
          </div>
        )}
      </Drawer>
    </div>
  )
}

type ColumnsTypeOf<T> = import('antd/es/table').ColumnsType<T>

function CloseForm({ alarmId, status, onAck, onClose, assignees, onReassign, busy }: {
  alarmId: number
  status: string
  onAck: () => void
  onClose: (resolution: string) => void
  assignees: { label: string; value: number }[]
  onReassign: (uid: number) => void
  busy: boolean
}) {
  const [form] = Form.useForm()
  const { message } = App.useApp()
  return (
    <Form
      form={form} layout="vertical"
      onFinish={(v) => {
        if (!v.resolution?.trim()) {
          message.warning('闭环必须填写处理措施')
          return
        }
        onClose(v.resolution)
        form.resetFields()
      }}
    >
      <Form.Item name="resolution" label="处理措施（闭环必填）" rules={[{ required: true, message: '请填写处理措施' }]}>
        <Input.TextArea rows={2} placeholder="如：更换前轴承后复测振动恢复正常" maxLength={500} />
      </Form.Item>
      <div style={{ display: 'flex', gap: 8 }}>
        {status === 'pending' && <Button onClick={onAck} loading={busy}>认领</Button>}
        <Select placeholder="转派给…" style={{ width: 150 }} options={assignees}
          onChange={(uid) => { if (uid) onReassign(uid) }} allowClear />
        <div style={{ flex: 1 }} />
        <Button type="primary" htmlType="submit" loading={busy}>闭环告警</Button>
      </div>
      <input type="hidden" value={alarmId} />
    </Form>
  )
}

export { ERROR_TYPE_LABELS }
