/* 移动布局：顶栏 + 内容 + 底部 Tab（电机 / 告警 / 我的），<900px 生效 */
import { Badge } from 'antd'
import { DashboardOutlined, BellOutlined, UserOutlined } from '@ant-design/icons'
import { Outlet, useLocation, useNavigate } from '@tanstack/react-router'
import { useMe, useAlarmSummary } from '../shared/api/hooks'
import { DesktopLayout } from './DesktopLayout'

export function ResponsiveLayout() {
  const me = useMe()
  const isMobile = useViewportMobile()

  if (me.isLoading) return <div style={{ padding: 40, color: '#667085' }}>加载中…</div>
  if (me.isError) {
    // 401 → client 已跳转登录
    return null
  }
  return isMobile ? <MobileFrame /> : <DesktopLayout />
}

function useViewportMobile() {
  const w = typeof window !== 'undefined' ? window.innerWidth : 1024
  return w <= 900
}

function MobileFrame() {
  const nav = useNavigate()
  const loc = useLocation()
  const me = useMe()
  const summary = useAlarmSummary()
  const tab = loc.pathname.startsWith('/alarms') ? 'alarms' : loc.pathname.startsWith('/me') ? 'me' : 'motors'
  return (
    <div style={{ minHeight: '100vh', background: '#F4F6F9', paddingBottom: 64 }}>
      <Outlet />
      <div style={{
        position: 'fixed', bottom: 0, left: 0, right: 0, height: 60, background: '#fff',
        borderTop: '1px solid #E2E8F0', display: 'flex', zIndex: 50,
      }}>
        {[
          { key: 'motors', icon: <DashboardOutlined />, label: '电机', path: '/motors', badge: 0 },
          { key: 'alarms', icon: <BellOutlined />, label: '告警', path: '/alarms', badge: (summary.data?.open ?? 0) },
          { key: 'me', icon: <UserOutlined />, label: '我的', path: '/me', badge: 0 },
        ].map((t) => (
          <div
            key={t.key}
            onClick={() => nav({ to: `${t.path}` })}
            style={{
              flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
              gap: 2, cursor: 'pointer', color: tab === t.key ? '#0B7285' : '#667085', fontSize: 11,
            }}
          >
            <Badge count={t.badge} size="small" offset={[2, -2]}>
              <span style={{ fontSize: 20 }}>{t.icon}</span>
            </Badge>
            {t.label}
          </div>
        ))}
        <div style={{ position: 'absolute', visibility: 'hidden' }}>{me.data?.displayName}</div>
      </div>
    </div>
  )
}
