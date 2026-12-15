/* 登录页：工号 + 密码，登录后带 redirect 回跳 */
import { useState } from 'react'
import { Button, Form, Input, App } from 'antd'
import { login } from '../shared/api/hooks'
import { UserOutlined, LockOutlined } from '@ant-design/icons'

export default function LoginPage() {
  const { message } = App.useApp()
  const [loading, setLoading] = useState(false)
  const params = new URLSearchParams(window.location.search)
  const redirect = params.get('redirect') ?? '/'

  const onFinish = async (v: { username: string; password: string }) => {
    setLoading(true)
    try {
      const d = await login(v.username.trim().toLowerCase(), v.password)
      message.success(`欢迎，${d.user.displayName}`)
      window.location.href = redirect
    } catch (e) {
      message.error((e as Error).message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div style={{
      minHeight: '100vh', display: 'grid', placeItems: 'center', background:
        'radial-gradient(1200px 600px at 20% -10%, #E6F4F6 0%, #F4F6F9 55%)',
    }}>
      <div style={{ width: 400, maxWidth: '92vw' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 22, justifyContent: 'center' }}>
          <div style={{ width: 40, height: 40, borderRadius: 12, background: '#0B7285', color: '#fff', display: 'grid', placeItems: 'center', fontWeight: 800, fontSize: 18 }}>M</div>
          <div>
            <div style={{ fontSize: 20, fontWeight: 800, letterSpacing: -0.3 }}>MotorPulse</div>
            <div style={{ fontSize: 12, color: '#667085' }}>大电机风险监测平台 · 水泥厂</div>
          </div>
        </div>
        <div className="card" style={{ padding: 24 }}>
          <Form layout="vertical" onFinish={onFinish} size="large">
            <Form.Item name="username" label="工号" rules={[{ required: true, message: '请输入工号' }]}>
              <Input prefix={<UserOutlined />} placeholder="如 admin / zhang" autoFocus />
            </Form.Item>
            <Form.Item name="password" label="密码" rules={[{ required: true, message: '请输入密码' }]}>
              <Input.Password prefix={<LockOutlined />} placeholder="密码" />
            </Form.Item>
            <Button type="primary" htmlType="submit" block loading={loading}>登录</Button>
          </Form>
          <div style={{ marginTop: 14, fontSize: 12, color: '#667085', lineHeight: 1.8 }}>
            演示账号：admin / Admin@123（管理员）<br />
            zhang / Zhang@123（工程师）· guest / Guest@123（只读）
          </div>
        </div>
      </div>
    </div>
  )
}
