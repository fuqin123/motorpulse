/* 策略与阈值：模板列表 + 编辑（影响预览替代审批）+ 采集设置 + 通知设置（admin） */
import { useState } from 'react'
import { Table, Modal, Form, InputNumber, Input, Button, Switch, Tag, Space, App, Card, Descriptions } from 'antd'
import { usePolicies, usePolicyMutations, useCollectSettings, useSaveCollectSettings, useNotifySettings, useSaveNotifySettings, useMe, useAuditLogs } from '../shared/api/hooks'
import type { PolicyTemplate, CollectSettings as CollectT, NotifySettings as NotifyT } from '../shared/api/types'

export default function PolicyPage() {
  const me = useMe()
  const isAdmin = me.data?.role === 'admin'
  const policies = usePolicies()
  const { save, remove, preview } = usePolicyMutations()
  const [editing, setEditing] = useState<PolicyTemplate | null>(null)
  const [creating, setCreating] = useState(false)
  const [form] = Form.useForm()

  const openEdit = async (t: PolicyTemplate | null) => {
    if (t) {
      const p = await preview.mutateAsync(t.id)
      setEditing(t)
      form.setFieldsValue({ ...t, name: t.name })
      Modal.info({
        title: '变更影响预览',
        content: `该模板（含产线/区域继承）将影响 ${p.count} 台电机：${p.motors.slice(0, 12).join('、')}${p.motors.length > 12 ? ' …' : ''}。保存后自动写审计日志。`,
      })
    } else {
      setCreating(true)
      form.resetFields()
    }
  }

  const doSave = async () => {
    const v = await form.validateFields()
    const payload: Record<string, unknown> = { ...v }
    if (editing) {
      save.mutate({ id: editing.id, payload, version: editing.version })
      setEditing(null)
    } else {
      save.mutate({ payload })
      setCreating(false)
    }
  }

  const columns = [
    { title: '模板', dataIndex: 'name', render: (v: string, t: PolicyTemplate) => <span><b>{v}</b>{t.isDefault && <Tag color="blue" style={{ marginLeft: 6 }}>默认</Tag>}</span> },
    { title: '温度上限', dataIndex: 'tempLimit', align: 'right' as const, render: (v: number, t: PolicyTemplate) => `${v} ℃（预警 −${t.tempWarnMargin}）` },
    { title: '振动上限', dataIndex: 'vibLimit', align: 'right' as const, render: (v: number) => `${v} mm/s` },
    { title: '不平衡', dataIndex: 'imbalanceLimitPct', align: 'right' as const, render: (v: number) => `${v}%` },
    { title: '过载', key: 'ol', render: (_: unknown, t: PolicyTemplate) => `额定×${t.currentBaseFactor}(1+${t.overloadDeviationPct}%)` },
    { title: '确认次数', dataIndex: 'confirmCount', align: 'right' as const, render: (v: number) => `${v} 次` },
    { title: '基线偏离', key: 'bl', render: (_: unknown, t: PolicyTemplate) => `温 ${t.tempDeviationPct}% / 流 ${t.currentDeviationPct}% / 振 ${t.vibrationDeviationPct}%` },
    { title: '电机数', dataIndex: 'motorCount', align: 'right' as const },
    {
      title: '', key: 'act', render: (_: unknown, t: PolicyTemplate) => isAdmin && (
        <Space>
          <a onClick={() => openEdit(t)}>编辑</a>
          {!t.isDefault && <a style={{ color: '#B32248' }} onClick={() => remove.mutate(t.id)}>删除</a>}
        </Space>
      ),
    },
  ]

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div style={{ display: 'flex', alignItems: 'center' }}>
        <div>
          <h1 style={{ fontSize: 16, fontWeight: 700 }}>策略与阈值</h1>
          <p style={{ fontSize: 12, color: '#667085' }}>
            继承链：电机 → 产线 → 区域 → 默认模板；单机可覆盖。变更无需审批：保存前影响预览，保存后写审计。下一周期生效。
          </p>
        </div>
        <div style={{ flex: 1 }} />
        {isAdmin && <Button type="primary" onClick={() => openEdit(null)}>新建模板</Button>}
      </div>

      <div className="card" style={{ padding: 0 }}>
        <Table size="middle" rowKey="id" loading={policies.isLoading} columns={columns} dataSource={policies.data ?? []} pagination={false} />
      </div>

      {isAdmin && <CollectSettingsCard />}
      {isAdmin && <NotifySettingsCard />}
      {isAdmin && <AuditCard />}

      <Modal
        open={!!editing || creating}
        title={editing ? `编辑模板：${editing.name}` : '新建模板'}
        onCancel={() => { setEditing(null); setCreating(false) }}
        onOk={doSave}
        confirmLoading={save.isPending}
        destroyOnHidden
      >
        <Form form={form} layout="vertical" initialValues={editing ?? undefined}>
          <Form.Item name="name" label="模板名称" rules={[{ required: true }]}>
            <Input placeholder="如：磨机主传" />
          </Form.Item>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 10 }}>
            <Form.Item name="tempLimit" label="温度上限 ℃" rules={[{ required: true }]}><InputNumber style={{ width: '100%' }} /></Form.Item>
            <Form.Item name="tempWarnMargin" label="预警余量 ℃"><InputNumber style={{ width: '100%' }} min={1} /></Form.Item>
            <Form.Item name="tempRiseLimit" label="温升限值 ℃/天"><InputNumber style={{ width: '100%' }} step={0.1} /></Form.Item>
            <Form.Item name="vibLimit" label="振动上限 mm/s" rules={[{ required: true }]}><InputNumber style={{ width: '100%' }} step={0.1} /></Form.Item>
            <Form.Item name="vibWarnRatio" label="振动预警比例"><InputNumber style={{ width: '100%' }} step={0.05} min={0.5} max={1} /></Form.Item>
            <Form.Item name="imbalanceLimitPct" label="不平衡限值 %"><InputNumber style={{ width: '100%' }} /></Form.Item>
            <Form.Item name="currentBaseFactor" label="电流基准系数"><InputNumber style={{ width: '100%' }} step={0.05} /></Form.Item>
            <Form.Item name="overloadDeviationPct" label="过载偏离 %"><InputNumber style={{ width: '100%' }} /></Form.Item>
            <Form.Item name="confirmCount" label="确认次数"><InputNumber style={{ width: '100%' }} min={1} max={10} /></Form.Item>
            <Form.Item name="tempDeviationPct" label="温度偏离基线 %"><InputNumber style={{ width: '100%' }} /></Form.Item>
            <Form.Item name="currentDeviationPct" label="电流偏离基线 %"><InputNumber style={{ width: '100%' }} /></Form.Item>
            <Form.Item name="vibrationDeviationPct" label="振动偏离基线 %"><InputNumber style={{ width: '100%' }} /></Form.Item>
          </div>
          <Form.Item name="isDefault" label="设为默认模板" valuePropName="checked"><Switch /></Form.Item>
        </Form>
      </Modal>
    </div>
  )
}

function CollectSettingsCard() {
  const cs = useCollectSettings()
  const save = useSaveCollectSettings()
  const [form] = Form.useForm()
  if (cs.isLoading) return null
  return (
    <Card title="采集设置" style={{ borderRadius: 12 }}>
      <Form form={form} layout="inline" initialValues={cs.data} onFinish={(v) => save.mutate(v as CollectT)}>
        <Form.Item name="periodMin" label="周期（分钟）" rules={[{ required: true }]}><InputNumber min={1} max={120} /></Form.Item>
        <Form.Item name="readTimeoutS" label="单点超时（秒）"><InputNumber min={1} max={10} /></Form.Item>
        <Form.Item name="breakerThreshold" label="熔断阈值（次）"><InputNumber min={2} max={20} /></Form.Item>
        <Form.Item name="breakerCooldownS" label="熔断冷却（秒）"><InputNumber min={10} max={600} /></Form.Item>
        <Form.Item name="retryMaxAttempts" label="补采次数上限"><InputNumber min={1} max={5} /></Form.Item>
        <Button htmlType="submit" type="primary" loading={save.isPending}>保存</Button>
      </Form>
    </Card>
  )
}

function NotifySettingsCard() {
  const ns = useNotifySettings()
  const save = useSaveNotifySettings()
  const { message } = App.useApp()
  if (ns.isLoading) return null
  const d = ns.data!
  const upd = (patch: Partial<NotifyT>) => save.mutate({ ...d, ...patch })
  return (
    <Card title="通知设置（飞书）" style={{ borderRadius: 12 }}>
      <Descriptions column={2} size="small">
        <Descriptions.Item label="级别开关">
          <Space>
            <span>严重 <Switch size="small" checked={d.switches.crit} onChange={(v) => upd({ switches: { ...d.switches, crit: v } })} /></span>
            <span>预警 <Switch size="small" checked={d.switches.warn} onChange={(v) => upd({ switches: { ...d.switches, warn: v } })} /></span>
            <span>提示 <Switch size="small" checked={d.switches.info} onChange={(v) => upd({ switches: { ...d.switches, info: v } })} /></span>
          </Space>
        </Descriptions.Item>
        <Descriptions.Item label="静默时段">
          <Space>
            <Switch size="small" checked={d.silent.enabled} onChange={(v) => upd({ silent: { ...d.silent, enabled: v } })} />
            <Input size="small" style={{ width: 70 }} defaultValue={d.silent.start} onBlur={(e) => upd({ silent: { ...d.silent, start: e.target.value } })} />
            至
            <Input size="small" style={{ width: 70 }} defaultValue={d.silent.end} onBlur={(e) => upd({ silent: { ...d.silent, end: e.target.value } })} />
          </Space>
        </Descriptions.Item>
        <Descriptions.Item label="值班群">{d.groupChatName}</Descriptions.Item>
        <Descriptions.Item label="升级链">
          {d.levels.map((l) => (
            <div key={l.level} style={{ fontSize: 12 }}>
              {l.level} 级：{l.target === 'owner' ? '电机负责人' : l.target} · 严重 {l.minutesCrit} 分钟 / 预警 {l.minutesWarn} 分钟未认领升级
            </div>
          ))}
        </Descriptions.Item>
      </Descriptions>
      <Space style={{ marginTop: 10 }}>
        <Button onClick={async () => {
          const { post } = await import('../shared/api/client')
          const r = await post<{ ok: boolean; detail: string }>('/api/v1/settings/notify/test')
          message.info(r.ok ? `测试消息已发出（${r.detail}）` : `发送失败：${r.detail}`)
        }}>发送测试消息到值班群</Button>
        <span style={{ fontSize: 12, color: '#667085' }}>未配置飞书凭据时为 mock 模式：通知落库并记录卡片内容，不真发。</span>
      </Space>
    </Card>
  )
}

function AuditCard() {
  const logs = useAuditLogs()
  return (
    <Card title="策略变更记录" style={{ borderRadius: 12 }}>
      <Table size="small" rowKey="id" pagination={false}
        dataSource={(logs.data?.items ?? []).slice(0, 8)}
        columns={[
          { title: '时间', dataIndex: 'at', width: 140 },
          { title: '操作人', dataIndex: 'actor', width: 100 },
          { title: '动作', dataIndex: 'action', width: 160 },
          { title: '对象', key: 'ent', render: (_, r) => `${r.entityType} ${r.entityId}` },
          { title: '影响台数', dataIndex: 'affectedCount', width: 80, align: 'right', render: (v) => v || '—' },
        ]} />
      <div style={{ fontSize: 12, color: '#667085', marginTop: 8 }}>变更自动记录操作人与影响台数；审计日志只追加，不提供修改与删除接口。</div>
    </Card>
  )
}
