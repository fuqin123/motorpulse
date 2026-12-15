/* 我的：账号信息 / 改密 / 我的关注 / 我的告警 /（admin）用户管理 */
import { useState } from 'react'
import { Card, Descriptions, Button, Form, Input, Table, Tag, Modal, App, Space, Switch, Select } from 'antd'
import { useMe, useUsers, useAlarms, useMotors, changePassword, logout } from '../shared/api/hooks'
import { useNavHref } from '../app/router'
import { LevelTag, StatusDot } from '../components/bits'
import { fmtDateTime, ruleLabel } from '../shared/format'
import { post, put } from '../shared/api/client'
import type { UserOut } from '../shared/api/types'

const OP_LABEL: Record<string, string> = { pending: '待处理', acknowledged: '处理中' }
const ROLE_LABEL: Record<string, string> = { admin: '管理员', engineer: '工程师', viewer: '只读' }

export default function MePage() {
  const me = useMe()
  const isAdmin = me.data?.role === 'admin'
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div>
        <h1 style={{ fontSize: 16, fontWeight: 700 }}>我的</h1>
        <p style={{ fontSize: 12, color: '#667085' }}>账号、权限、关注与通知设置</p>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
        <AccountCard />
        <FollowCard />
      </div>
      <MyAlarmsCard />
      {isAdmin && <UserAdminCard />}
    </div>
  )
}

function AccountCard() {
  const me = useMe()
  const { message } = App.useApp()
  const [form] = Form.useForm()
  const u = me.data
  if (!u) return null
  return (
    <Card title="账号与权限" style={{ borderRadius: 12 }}>
      <Descriptions column={1} size="small">
        <Descriptions.Item label="姓名">{u.displayName}（{u.username}）</Descriptions.Item>
        <Descriptions.Item label="部门">{u.department} · {u.jobTitle}</Descriptions.Item>
        <Descriptions.Item label="角色">
          <Tag color="blue">{{ admin: '系统管理员', engineer: '设备工程师', viewer: '只读' }[u.role]}</Tag>
          数据范围：{u.dataScope === 'all' ? '全部电机' : '仅我负责的电机'}
        </Descriptions.Item>
        <Descriptions.Item label="飞书绑定">{u.feishuOpenId ? '已绑定' : '未绑定（联系管理员）'}</Descriptions.Item>
        <Descriptions.Item label="最近登录">{u.lastLoginAt ? fmtDateTime(u.lastLoginAt) : '—'}</Descriptions.Item>
      </Descriptions>
      <div style={{ fontSize: 12, color: '#667085', margin: '8px 0' }}>
        {u.role === 'engineer' && '工程师：可认领/闭环/转派告警、召测、关注与导出。'}
        {u.role === 'viewer' && '只读：可查看全部页面与关注，不能操作。'}
        {u.role === 'admin' && '管理员：全部权限，含台账维护、策略、设置与账号管理。'}
      </div>
      <Form form={form} layout="inline" onFinish={async (v) => {
        try {
          await changePassword(v.oldPassword, v.newPassword)
          message.success('密码已修改')
          form.resetFields()
        } catch (e) {
          message.error((e as Error).message)
        }
      }}>
        <Form.Item name="oldPassword"><Input.Password placeholder="原密码" size="small" style={{ width: 140 }} /></Form.Item>
        <Form.Item name="newPassword" rules={[{ min: 8, message: '至少 8 位' }]}><Input.Password placeholder="新密码（≥8 位）" size="small" style={{ width: 150 }} /></Form.Item>
        <Button htmlType="submit" size="small">修改密码</Button>
        <Button size="small" type="link" onClick={async () => { await logout(); window.location.href = '/login' }}>退出登录</Button>
      </Form>
    </Card>
  )
}

function FollowCard() {
  const me = useMe()
  const nav = useNavHref()
  const motors = useMotors({ pageSize: 100 })
  // 关注列表：后端未提供聚合接口，从详情接口逐个拉太重；这里以"我负责的电机"做代理展示
  const mine = (motors.data?.items ?? []).filter((m) => m.ownerName === me.data?.displayName)
  return (
    <Card title="我负责 / 关注的电机" style={{ borderRadius: 12 }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        {mine.map((m) => (
          <div key={m.code} onClick={() => nav(`/motors/${m.code}`)}
            style={{ display: 'flex', justifyContent: 'space-between', padding: '6px 8px', border: '1px solid #EDF1F6', borderRadius: 8, cursor: 'pointer', fontSize: 12.5 }}>
            <span><b>{m.code}</b> {m.name}</span>
            <span><StatusDot status={m.status} /> {fmtDateTime(m.slotAt)}</span>
          </div>
        ))}
        {!mine.length && <div style={{ color: '#667085' }}>没有分配给我的电机；单机详情页可"关注"任意电机。</div>}
      </div>
    </Card>
  )
}

function MyAlarmsCard() {
  const nav = useNavHref()
  const alarms = useAlarms({ status: 'open', mine: true, pageSize: 10 })
  return (
    <Card title="与我相关的未闭环告警" style={{ borderRadius: 12 }}>
      <Table size="small" rowKey="id" pagination={false}
        dataSource={alarms.data?.items ?? []}
        onRow={(a) => ({ onClick: () => nav(`/alarms?alarm=${a.id}`), style: { cursor: 'pointer' } })}
        columns={[
          { title: '编号', dataIndex: 'code', width: 90 },
          { title: '级别', dataIndex: 'level', width: 70, render: (v) => <LevelTag level={v} /> },
          { title: '对象', key: 'obj', render: (_, a) => `${a.motorCode ?? ''} ${a.motorName ?? ''}` },
          { title: '规则', key: 'rule', render: (_, a) => ruleLabel(a.ruleType) },
          { title: '状态', dataIndex: 'status', width: 90, render: (v: string) => OP_LABEL[v] ?? v },
          { title: '触发', dataIndex: 'triggeredAt', width: 110, render: (v) => fmtDateTime(v) },
        ]} />
    </Card>
  )
}

function UserAdminCard() {
  const users = useUsers()
  const { message } = App.useApp()
  const qc = useInvalidate()
  const [editing, setEditing] = useState<UserOut | null>(null)
  const [form] = Form.useForm()
  const isAdminOp = (fn: () => Promise<unknown>, ok: string) => fn().then(() => { message.success(ok); qc() }).catch((e: Error) => message.error(e.message))

  return (
    <Card title="账号管理（管理员）" style={{ borderRadius: 12 }} extra={
      <Button size="small" onClick={() => { setEditing({} as UserOut); form.resetFields() }}>新建账号</Button>
    }>
      <Table<UserOut> size="small" rowKey="id" pagination={false} dataSource={users.data ?? []}
        columns={[
          { title: '工号', dataIndex: 'username', width: 90 },
          { title: '姓名', dataIndex: 'displayName', width: 90 },
          { title: '部门', dataIndex: 'department', width: 90 },
          { title: '角色', dataIndex: 'role', width: 90, render: (v: string) => <Tag>{ROLE_LABEL[v]}</Tag> },
          { title: '范围', dataIndex: 'dataScope', width: 90, render: (v) => (v === 'all' ? '全部' : '仅负责') },
          { title: '飞书', dataIndex: 'feishuOpenId', width: 80, render: (v) => (v ? '已绑定' : '—') },
          {
            title: '状态', dataIndex: 'status', width: 90,
            render: (v: string, r) => <Switch size="small" checked={v === 'active'} onChange={(on) => isAdminOp(() => put(`/api/v1/users/${r.id}/status`, { status: on ? 'active' : 'disabled' }), on ? '已启用' : '已禁用')} />,
          },
          { title: '最近登录', dataIndex: 'lastLoginAt', render: (v) => fmtDateTime(v) },
          {
            title: '', key: 'act',
            render: (_, r) => (
              <Space>
                <a onClick={() => { setEditing(r); form.setFieldsValue(r) }}>编辑</a>
                <a onClick={() => {
                  const pwd = window.prompt(`为 ${r.displayName} 设置新密码（≥8 位）：`)
                  if (pwd) isAdminOp(() => put(`/api/v1/users/${r.id}/password`, { newPassword: pwd }), '密码已重置')
                }}>重置密码</a>
              </Space>
            ),
          },
        ]} />

      <Modal
        open={!!editing} title={editing?.id ? `编辑：${editing.displayName}` : '新建账号'}
        onCancel={() => setEditing(null)}
        onOk={async () => {
          const v = await form.validateFields()
          if (editing?.id) {
            await isAdminOp(() => put(`/api/v1/users/${editing.id}`, v), '已保存')
          } else {
            await isAdminOp(() => post('/api/v1/users', v), '已创建，首次登录需改密')
          }
          setEditing(null)
        }}
        destroyOnHidden
      >
        <Form form={form} layout="vertical">
          {!editing?.id && <Form.Item name="username" label="工号（登录名）" rules={[{ required: true }]}><Input /></Form.Item>}
          <Form.Item name="displayName" label="姓名" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="department" label="部门"><Input /></Form.Item>
          <Form.Item name="jobTitle" label="职务"><Input /></Form.Item>
          <Form.Item name="phone" label="手机号（用于飞书绑定）"><Input /></Form.Item>
          {!editing?.id && <Form.Item name="password" label="初始密码" rules={[{ required: true, min: 8 }]}><Input.Password /></Form.Item>}
          <Form.Item name="role" label="角色" rules={[{ required: true }]} initialValue="engineer">
            <Select options={[
              { label: '设备工程师', value: 'engineer' },
              { label: '只读', value: 'viewer' },
              { label: '系统管理员', value: 'admin' },
            ]} />
          </Form.Item>
          <Form.Item name="dataScope" label="数据范围" initialValue="all">
            <Select options={[
              { label: '全部电机', value: 'all' },
              { label: '仅负责的电机', value: 'own' },
            ]} />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  )
}

function useInvalidate() {
  return () => window.location.reload()
}
