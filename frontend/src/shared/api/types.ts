/* API 类型：与后端 Pydantic 响应（camelCase）对齐。
   注：后续可接 orval 从 /api/v1/openapi.json 自动生成，当前为手写对齐（见 DEVLOG）。 */

export interface UserOut {
  id: number
  username: string
  displayName: string
  department: string
  jobTitle: string
  phone: string
  role: 'admin' | 'engineer' | 'viewer'
  dataScope: 'all' | 'own'
  feishuOpenId: string
  status: string
  mustChangePassword: boolean
  lastLoginAt?: string | null
}

export interface Kpi {
  total: number
  online: number
  ok: number
  warn: number
  crit: number
  off: number
  avgTemp: number | null
  avgLoad: number | null
  openAlarms: number
  critAlarms: number
}

export interface LineHealth {
  code: string
  name: string
  count: number
  avgTemp: number | null
  avgLoad: number | null
  statusCounts: Record<string, number>
}

export interface ZoneHealth {
  code: string
  name: string
  color: string
  count: number
  ok: number
  warn: number
  crit: number
  off: number
  avgTemp: number | null
  avgLoad: number | null
  lines: LineHealth[]
}

export interface PriorityAlarm {
  id: number
  code: string
  level: string
  title: string
  ruleType: string
  motorCode: string | null
  motorName: string
  ownerName: string
  triggeredAt: string
  status: string
}

export interface Overview {
  kpi: Kpi
  zoneHealth: ZoneHealth[]
  priorityAlarms: PriorityAlarm[]
  collector: { collectorOnline: boolean; lastHeartbeatAt?: string | null; feishuWsConnected?: boolean }
  lastSlotAt: string | null
  cycleNote: string
}

export interface MotorRow {
  id: number
  code: string
  name: string
  zoneCode: string
  zoneName: string
  zoneColor: string
  lineCode: string
  lineName: string
  ownerName: string
  powerClass: 'H' | 'M' | 'L'
  ratedKw: number
  ratedVolt: number
  ratedCurrentA: number
  runningCurrentMinA: number
  offCurrentMaxA: number
  vfdModel: string
  installDate?: string | null
  lastMaintDate?: string | null
  location: string
  policyTemplateId?: number | null
  enabled: boolean
  temp: number | null
  currentA: number | null
  currentB: number | null
  currentC: number | null
  avgCurrent: number | null
  loadPct: number | null
  imbalancePct: number | null
  vibX: number | null
  vibY: number | null
  vibZ: number | null
  vibTotal: number | null
  operatingState: 'running' | 'standby' | 'off' | null
  status: 'ok' | 'warn' | 'crit' | 'off'
  quality: number
  slotAt: string | null
}

export interface PageData<T> {
  items: T[]
  total: number
  page: number
  pageSize: number
}

export interface SensorOut {
  id: number
  code: string
  kind: 'temperature' | 'current' | 'vibration'
  name: string
  slaveId: number
  registerAddress: number
  registerCount: number
  scale: number
  unit: string
  gatewayId: number
  enabled: boolean
}

export interface MotorDetail extends MotorRow {
  followed: boolean
  sensors: SensorOut[]
  latest: Partial<MotorRow>
}

export interface AlarmRow {
  id: number
  code: string
  category: 'link' | 'condition'
  ruleType: string
  level: 'crit' | 'warn' | 'info'
  status: 'pending' | 'acknowledged' | 'closed'
  title: string
  description: string
  advice: string
  value: number | null
  valueText: string | null
  limitText: string | null
  breachCount: number
  firstBreachedAt: string
  triggeredAt: string
  recoveryAt?: string | null
  ackedAt?: string | null
  ackedByName?: string | null
  closedAt?: string | null
  closeReason?: string | null
  resolution?: string | null
  assignedToName?: string | null
  escalationLevel: number
  escalationDueAt?: string | null
  motorCode?: string | null
  motorName?: string | null
  ownerName?: string
  sensorCode?: string | null
  gatewayCode?: string | null
}

export interface TimelineEvent {
  event: string
  at: string
  actor: string
  detail?: Record<string, unknown> | null
}

export interface AlarmDetail extends AlarmRow {
  timeline: TimelineEvent[]
}

export interface GatewayState {
  id: number
  code: string
  name: string
  host: string
  port: number
  framer: string
  enabled: boolean
  consecutiveFailures: number
  breakerOpen: boolean
  breakerOpenedAt?: string | null
  lastOkAt?: string | null
}

export interface Sli {
  windowHours: number
  cycleCount: number
  cycleRate: number | null
  sensorReads: number
  sensorSuccessRate: number | null
  mainCycleSuccessRate: number | null
  freshnessP95Sec: number | null
  retriesDone: number
  retriesFailed: number
  backfillRecoveryRate: number | null
  avgCycleDurationMs: number | null
}

export interface CycleRow {
  id: number
  slotAt: string
  status: string
  startedAt: string
  finishedAt?: string | null
  durationMs?: number | null
  totalSensors: number
  okSensors: number
  failedSensors: number
}

export interface RetryRow {
  id: number
  cycleId: number
  slotAt: string
  sensorId: number
  sensorCode: string
  motorCode: string
  attempt: number
  nextAttemptAt: string
  status: string
  lastError: string
}

export interface SensorHealth {
  sensorId: number
  sensorCode: string
  motorCode: string
  gatewayCode: string
  lastOkAt?: string | null
  lastErrorType?: string | null
  lastErrorMsg?: string | null
  consecutiveFailures: number
  ok24h: number
  fail24h: number
  status: string
}

export interface ReadFailureRow {
  id: number
  cycleId: number
  sensorCode: string
  motorCode: string
  errorType: string
  errorMsg: string
  attempt: number
  createdAt: string
}

export interface ChainStatus extends Record<string, unknown> {
  collectorOnline: boolean
  lastHeartbeatAt?: string | null
  gateways: GatewayState[]
  gatewayTotal: number
  gatewayBreakerOpen: number
  sensorTotal: number
  sensorCounts: Record<string, number>
  currentCycleId?: number | null
  startedAt?: string | null
}

export interface TopologyGateway {
  code: string
  name: string
  host: string
  port: number
  framer: string
  enabled: boolean
  breakerOpen: boolean
  consecutiveFailures: number
  lastOkAt?: string | null
  motorCount: number
  sensorCount: number
  motors: { code: string; name: string; status: string; sensors: { code: string; kind: string; enabled: boolean }[] }[]
}

export interface PolicyTemplate {
  id: number
  name: string
  isDefault: boolean
  version: number
  tempLimit: number
  tempWarnMargin: number
  tempRiseLimit: number
  currentBaseFactor: number
  overloadDeviationPct: number
  imbalanceLimitPct: number
  vibLimit: number
  vibWarnRatio: number
  confirmCount: number
  tempDeviationPct: number
  currentDeviationPct: number
  vibrationDeviationPct: number
  baselineDays: number
  offlineCycles: number
  motorCount?: number
}

export interface SeriesItem {
  t: string
  v: number | null
  min?: number | null
  max?: number | null
  a?: number | null
  b?: number | null
  c?: number | null
  x?: number | null
  y?: number | null
  z?: number | null
  backfilled?: boolean
}

export interface SeriesResp {
  motor: string
  metric: string
  range: string
  granularity: string
  items: SeriesItem[]
}

export interface TrendItem {
  hourAt: string
  avgTemp: number | null
  avgLoad: number | null
  avgVib: number | null
  sampleCount: number
}

export interface CollectSettings {
  periodMin: number
  readTimeoutS: number
  cycleBudgetRatio: number
  retryBackoffMin: number[]
  retryMaxAttempts: number
  breakerThreshold: number
  breakerCooldownS: number
}

export interface NotifySettings {
  switches: { crit: boolean; warn: boolean; info: boolean }
  silent: { enabled: boolean; start: string; end: string }
  groupChatId: string
  groupChatName: string
  levels: { level: number; target: string; minutesCrit: number; minutesWarn: number }[]
}

export interface AuditLogRow {
  id: number
  at: string
  actor: string
  action: string
  entityType: string
  entityId: string
  before?: Record<string, unknown> | null
  after?: Record<string, unknown> | null
  affectedCount: number
  ip: string
}

export interface MotorPolicy {
  motorCode: string
  template: { id: number; name: string } | null
  source: 'motor' | 'line' | 'zone' | 'default'
  override: Record<string, number | null>
  effective: Record<string, number>
}
