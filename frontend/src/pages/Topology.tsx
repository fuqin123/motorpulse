/* 设备与链路：网关 → 电机 → 传感器 SVG 拓扑 + 明细表 */
import { Badge, Spin } from 'antd'
import { useTopology } from '../shared/api/hooks'
import { statusLabel, sinceNow } from '../shared/format'
import { colors } from '../styles/theme'

export default function TopologyPage() {
  const topo = useTopology()
  if (topo.isLoading) return <Spin style={{ display: 'block', margin: '80px auto' }} />
  const gateways = topo.data?.gateways ?? []
  const STATUS_COLOR: Record<string, string> = { ok: colors.ok, warn: colors.warn, crit: colors.crit, off: colors.off }

  const gwHeight = 190
  const height = gateways.length * (gwHeight + 14) + 40
  const gwY = (i: number) => 30 + i * (gwHeight + 14)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div>
        <h1 style={{ fontSize: 16, fontWeight: 700 }}>设备与链路</h1>
        <p style={{ fontSize: 12, color: '#667085' }}>
          传感器（LoRa）→ 网关（RTU over TCP）→ collector → 平台。一次网关断连只生成一条链路告警，其下传感器不单独建单。
        </p>
      </div>

      <div className="card" style={{ overflowX: 'auto' }}>
        <svg width="1000" height={height} style={{ minWidth: 900 }}>
          <defs>
            <linearGradient id="gwg" x1="0" y1="0" x2="1" y2="0">
              <stop offset="0%" stopColor="#0B7285" />
              <stop offset="100%" stopColor="#0E7490" />
            </linearGradient>
          </defs>
          <text x="10" y="20" fontSize="12" fill="#667085">传感器 / 变频器（LoRa 470MHz）</text>
          <text x="560" y="20" fontSize="12" fill="#667085">网关 ×5（Modbus RTU over TCP）</text>
          <text x="880" y="20" fontSize="12" fill="#667085">collector</text>
          {gateways.map((g, gi) => {
            const shown = g.motors.slice(0, 6)
            const color = g.breakerOpen ? colors.crit : colors.ok
            return (
              <g key={g.code} transform={`translate(0, ${gwY(gi)})`}>
                {/* 传感器节点 */}
                {shown.map((m, si) => (
                  <g key={m.code} transform={`translate(10, ${12 + si * 28})`}>
                    <circle cx={7} cy={7} r={5} fill={STATUS_COLOR[m.status] ?? colors.ok} />
                    <text x={18} y={11} fontSize="11" fill="#41506B">{m.code} {m.name.slice(0, 8)} ×{m.sensors.length}</text>
                    <line x1={Math.min(230, 18 + m.code.length * 8 + m.name.length * 12 + 20)} y1={7} x2={540} y2={gwHeight / 2 - 40} stroke="#CBD5E1" strokeWidth={1} strokeDasharray={g.breakerOpen ? '4 3' : undefined} />
                  </g>
                ))}
                {g.motorCount > shown.length && (
                  <text x={18} y={12 + shown.length * 28 + 12} fontSize="11" fill="#667085">… 共 {g.motorCount} 台 / {g.sensorCount} 点位</text>
                )}
                {/* 网关节点 */}
                <rect x={545} y={gwHeight / 2 - 56} width={230} height={92} rx={10} fill="#F7F9FC" stroke={color} strokeWidth={1.5} />
                <text x={560} y={gwHeight / 2 - 34} fontSize="13" fontWeight="700" fill="#0B1220">{g.code}</text>
                <text x={560} y={gwHeight / 2 - 16} fontSize="11" fill="#41506B">{g.host}:{g.port} · {g.framer.toUpperCase()}</text>
                <text x={560} y={gwHeight / 2 + 2} fontSize="11" fill={color}>
                  {g.breakerOpen ? `熔断中 · 连续失败 ${g.consecutiveFailures}` : `在线 · 最近成功 ${sinceNow(g.lastOkAt)}`}
                </text>
                {/* collector */}
                <line x1={775} y1={gwHeight / 2 - 10} x2={880} y2={gwHeight / 2 - 10} stroke="#0B7285" strokeWidth={2} />
                <polygon points="880,14 880,26 872,20" transform={`translate(0, ${gwHeight / 2 - 20})`} fill="#0B7285" />
                <text x={890} y={gwHeight / 2 - 6} fontSize="12" fontWeight="700" fill="#0B7285">collector</text>
                <text x={890} y={gwHeight / 2 + 12} fontSize="11" fill="#667085">15 分钟 / 轮</text>
              </g>
            )
          })}
        </svg>
      </div>

      <div className="card">
        <div className="card-title"><h3>网关明细</h3></div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: 10 }}>
          {gateways.map((g) => (
            <div key={g.code} style={{ border: '1px solid #EDF1F6', borderRadius: 10, padding: '10px 12px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                <b>{g.code} · {g.name}</b>
                <Badge status={g.breakerOpen ? 'error' : g.enabled ? 'success' : 'default'}
                  text={g.breakerOpen ? '熔断中' : g.enabled ? '在线' : '停用'} />
              </div>
              <div style={{ fontSize: 12, color: '#667085' }}>{g.host}:{g.port} · {g.framer.toUpperCase()} · 固件见台账</div>
              <div style={{ fontSize: 12, color: '#667085' }}>{g.motorCount} 台电机 · {g.sensorCount} 个点位</div>
              <div style={{ fontSize: 12, color: '#667085' }}>最近成功 {sinceNow(g.lastOkAt)}</div>
              <div style={{ marginTop: 6, display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                {g.motors.filter((m) => m.status !== 'ok').slice(0, 6).map((m) => (
                  <span key={m.code} style={{ fontSize: 11, padding: '1px 6px', borderRadius: 6, background: STATUS_COLOR[m.status] + '1a', color: STATUS_COLOR[m.status] }}>
                    {m.code} {statusLabel(m.status)}
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
