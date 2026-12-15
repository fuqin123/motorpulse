/* 桌面布局：侧栏（分组导航 + 区域 + 用户行）+ 顶栏（标题、采集状态、密度、用户菜单） */
import { useMemo, useState } from 'react'
import { Layout, Menu, Input, Dropdown } from 'antd'
import {
  AppstoreOutlined, ApiOutlined, ApartmentOutlined, ControlOutlined,
  DashboardOutlined, BellOutlined, LogoutOutlined, ReloadOutlined, SettingOutlined,
  LineChartOutlined, UserOutlined,
} from '@ant-design/icons'
import { Outlet, useLocation, useRouter } from '@tanstack/react-router'
import { useMe, useZones, useSystemStatus, logout } from '../shared/api/hooks'
import { fmtTime } from '../shared/format'
import { useUi } from './store'

const { Sider, Header, Content } = Layout

export function DesktopLayout() {
  const router = useRouter()
  const loc = useLocation()
  const compact = useUi((s) => s.compact)
  const toggleCompact = useUi((s) => s.toggleCompact)
  const me = useMe()
  const zones = useZones()
  const sys = useSystemStatus()
  const [search, setSearch] = useState('')

  const user = me.data
  const menuItems = useMemo(() => {
    const zoneChildren = (zones.data ?? []).map((z) => ({
      key: `/motors?zone=${z.code}`,
      icon: <span style={{ width: 8, height: 8, borderRadius: 2, background: z.color, display: 'inline-block' }} />,
      label: z.name,
    }))
    return [
      { key: '/', icon: <AppstoreOutlined />, label: '监测总览' },
      { key: '/motors', icon: <DashboardOutlined />, label: '电机台账' },
      { type: 'group' as const, label: '分析', children: [
        { key: '/analysis', icon: <LineChartOutlined />, label: '对比分析' },
        { key: '/alarms', icon: <BellOutlined />, label: '告警中心' },
        { key: '/collection', icon: <ApiOutlined />, label: '采集健康' },
      ]},
      { type: 'group' as const, label: '设备', children: [
        { key: '/topology', icon: <ApartmentOutlined />, label: '设备与链路' },
      ]},
      { type: 'group' as const, label: '配置', children: [
        { key: '/policy', icon: <ControlOutlined />, label: '策略与阈值' },
        ...(user?.role === 'admin' ? [{ key: '/me', icon: <SettingOutlined />, label: '账号与审计' }] : []),
      ]},
      { type: 'group' as const, label: '区域', children: zoneChildren },
    ]
  }, [zones.data, user])

  const selected = useMemo(() => {
    const p = loc.pathname
    if (p.startsWith('/motors')) return p === '/motors' && loc.search['zone'] ? `/motors?zone=${String(loc.search['zone'])}` : '/motors'
    return p === '' ? '/' : p
  }, [loc])

  const onSearch = (v: string) => {
    if (v.trim()) router.navigate({ href: `/motors?q=${encodeURIComponent(v.trim())}` })
  }

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Sider width={224} style={{ borderRight: '1px solid #E2E8F0', position: 'fixed', left: 0, top: 0, bottom: 0, zIndex: 40, overflow: 'auto' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 9, padding: '14px 14px 12px', borderBottom: '1px solid #EDF1F6' }}>
          <div style={{ width: 30, height: 30, borderRadius: 9, background: '#0B7285', display: 'grid', placeItems: 'center', color: '#fff', fontWeight: 800, fontSize: 14 }}>M</div>
          <div>
            <div style={{ fontWeight: 700, letterSpacing: -0.2 }}>MotorPulse</div>
            <div style={{ fontSize: 11, color: '#667085' }}>大电机风险监测</div>
          </div>
        </div>
        <Menu
          mode="inline"
          items={menuItems}
          selectedKeys={[selected]}
          style={{ borderInlineEnd: 'none', paddingTop: 6 }}
          onClick={({ key }) => {
            router.navigate({ href: key })
          }}
        />
        {user && (
          <div style={{ margin: 12, padding: 10, border: '1px solid #EDF1F6', borderRadius: 10, fontSize: 12 }}>
            <div style={{ fontWeight: 600 }}>{user.displayName}</div>
            <div style={{ color: '#667085' }}>{user.department} · {user.jobTitle}</div>
            <div style={{ color: '#667085', marginTop: 2 }}>工号 {user.username}</div>
          </div>
        )}
      </Sider>
      <Layout style={{ marginLeft: 224 }}>
        <Header style={{
          height: 56, background: '#fff', borderBottom: '1px solid #E2E8F0',
          display: 'flex', alignItems: 'center', gap: 16, padding: '0 16px', position: 'sticky', top: 0, zIndex: 30,
        }}>
          <Input.Search
            placeholder="搜索电机编码 / 名称…"
            prefix={<span style={{ color: '#667085' }}>/</span>}
            style={{ width: 260 }}
            allowClear
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onSearch={onSearch}
          />
          <div style={{ flex: 1 }} />
          <span style={{ fontSize: 12, color: sys.data?.collectorOnline ? '#0F7B52' : '#B32248' }}>
            {sys.data?.collectorOnline ? `collector 在线 · 上轮 ${sys.data.lastCycle ? fmtTime(sys.data.lastCycle.finishedAt) : '—'} · ${sys.data.lastCycle?.durationMs ? Math.round(sys.data.lastCycle.durationMs / 1000) + ' 秒' : ''}` : 'collector 离线'}
          </span>
          <span style={{ fontSize: 12, color: sys.data?.feishuWs ? '#0F7B52' : '#667085' }}>
            飞书 {sys.data?.feishuWs ? '已连接' : 'mock'}
          </span>
          <ReloadOutlined onClick={() => window.location.reload()} style={{ cursor: 'pointer' }} />
          <Dropdown menu={{
            items: [
              { key: 'density', icon: <AppstoreOutlined />, label: compact ? '切换舒适密度' : '切换紧凑密度', onClick: toggleCompact },
              { key: 'logout', icon: <LogoutOutlined />, label: '退出登录', onClick: async () => { await logout(); window.location.href = '/login' } },
            ],
          }}>
            <span style={{ cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 6 }}>
              <UserOutlined /> {user?.displayName ?? '…'}
            </span>
          </Dropdown>
        </Header>
        <Content style={{ padding: 16, maxWidth: 1440, width: '100%', margin: '0 auto' }}>
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  )
}

