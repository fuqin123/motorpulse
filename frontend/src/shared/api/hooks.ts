/* TanStack Query hooks：按域组织，轮询间隔按 12.5 数据获取策略 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { App } from 'antd'
import { get, post, put, del } from './client'
import type {
  AlarmDetail, AlarmRow, AuditLogRow, ChainStatus, CollectSettings,
  CycleRow, GatewayState, MotorDetail, MotorPolicy, MotorRow, NotifySettings, Overview,
  PageData, PolicyTemplate, ReadFailureRow, RetryRow, SensorHealth, SeriesResp,
  Sli, TopologyGateway, TrendItem, UserOut,
} from './types'

// ---- 认证 ----
export function useMe() {
  return useQuery({
    queryKey: ['me'],
    queryFn: () => get<UserOut>('/api/v1/auth/me'),
    staleTime: 60_000,
    retry: false,
  })
}

// ---- 总览（30s 轮询） ----
export function useOverview() {
  return useQuery({
    queryKey: ['overview'],
    queryFn: () => get<Overview>('/api/v1/overview'),
    refetchInterval: 30_000,
    staleTime: 30_000,
  })
}

export function useTrend(hours = 24) {
  return useQuery({
    queryKey: ['trend', hours],
    queryFn: () => get<{ items: TrendItem[] }>('/api/v1/overview/trend', { hours }),
    staleTime: 60_000,
    refetchInterval: 60_000,
  })
}

export function useRuleDist(days = 7) {
  return useQuery({
    queryKey: ['rule-dist', days],
    queryFn: () => get<{ days: number; items: { rule: string; level: string; count: number }[] }>('/api/v1/overview/rule-dist', { days }),
    staleTime: 60_000,
  })
}

export function useLoop(days = 7) {
  return useQuery({
    queryKey: ['loop', days],
    queryFn: () => get<{ triggered: number; acked: number; autoClosed: number; manualClosed: number }>('/api/v1/overview/loop', { days }),
    staleTime: 60_000,
  })
}

// ---- 台账 ----
export interface MotorFilter {
  q?: string
  zone?: string
  line?: string
  status?: string
  power?: string
  owner?: string
  sort?: string
  order?: string
  page?: number
  pageSize?: number
}

export function useMotors(filter: MotorFilter) {
  return useQuery({
    queryKey: ['motors', filter],
    queryFn: () => get<PageData<MotorRow>>('/api/v1/motors', { ...filter, pageSize: filter.pageSize ?? 100 }),
    staleTime: 30_000,
    refetchInterval: 30_000,
    placeholderData: (prev) => prev,
  })
}

export function useMotor(code: string | undefined) {
  return useQuery({
    queryKey: ['motor', code],
    queryFn: () => get<MotorDetail>(`/api/v1/motors/${code}`),
    enabled: !!code,
    staleTime: 30_000,
    refetchInterval: 30_000,
  })
}

export function useMotorSeries(code: string | undefined, metric: string, range: string, date?: string) {
  return useQuery({
    queryKey: ['series', code, metric, range, date],
    queryFn: () => get<SeriesResp>(`/api/v1/motors/${code}/series`, { metric, range, date }),
    enabled: !!code,
    staleTime: range === '24h' ? 60_000 : 300_000,
    refetchInterval: range === '24h' ? 60_000 : false,
  })
}

export function useSiblings(code: string | undefined) {
  return useQuery({
    queryKey: ['siblings', code],
    queryFn: () => get<{ lineCode: string; items: { code: string; name: string; powerClass: string; temp: number; loadPct: number | null; vibTotal: number | null; status: string; rank: number }[] }>(`/api/v1/motors/${code}/siblings`),
    enabled: !!code,
    staleTime: 60_000,
  })
}

export function useMotorPolicy(code: string | undefined) {
  return useQuery({
    queryKey: ['motor-policy', code],
    queryFn: () => get<MotorPolicy>(`/api/v1/policies/motors/${code}`),
    enabled: !!code,
    staleTime: 60_000,
  })
}

export function useZones() {
  return useQuery({
    queryKey: ['zones'],
    queryFn: () => get<{ id: number; code: string; name: string; color: string }[]>('/api/v1/zones'),
    staleTime: 300_000,
  })
}

export function useLines(zone?: string) {
  return useQuery({
    queryKey: ['lines', zone],
    queryFn: () => get<{ id: number; zoneId: number; code: string; name: string }[]>('/api/v1/lines', { zone }),
    staleTime: 300_000,
  })
}

export function useFollowMutation() {
  const qc = useQueryClient()
  const { message } = App.useApp()
  return {
    follow: useMutation({
      mutationFn: (code: string) => post(`/api/v1/motors/${code}/follow`),
      onSuccess: () => {
        void qc.invalidateQueries({ queryKey: ['motor'] })
        message.success('已关注')
      },
    }),
    unfollow: useMutation({
      mutationFn: (code: string) => del(`/api/v1/motors/${code}/follow`),
      onSuccess: () => {
        void qc.invalidateQueries({ queryKey: ['motor'] })
        message.success('已取消关注')
      },
    }),
  }
}

export function usePollMutation() {
  const qc = useQueryClient()
  const { message } = App.useApp()
  return useMutation({
    mutationFn: (code: string) => post<{ status: string; result: Record<string, unknown> }>(`/api/v1/motors/${code}/poll`),
    onSuccess: (d) => {
      if (d.status === 'done') {
        message.success('召测完成，数据已刷新')
        void qc.invalidateQueries({ queryKey: ['motor'] })
        void qc.invalidateQueries({ queryKey: ['motors'] })
      } else {
        message.warning('召测超时，结果稍后可在命令记录中查看')
      }
    },
    onError: (e: Error) => message.error(e.message),
  })
}

// ---- 告警 ----
export interface AlarmFilter {
  status?: string
  level?: string
  category?: string
  motor?: string
  mine?: boolean
  q?: string
  sort?: string
  page?: number
  pageSize?: number
}

export function useAlarms(filter: AlarmFilter) {
  return useQuery({
    queryKey: ['alarms', filter],
    queryFn: () => get<PageData<AlarmRow>>('/api/v1/alarms', { ...filter, pageSize: filter.pageSize ?? 20 }),
    refetchInterval: 30_000,
    staleTime: 30_000,
    placeholderData: (prev) => prev,
  })
}

export function useAlarmSummary() {
  return useQuery({
    queryKey: ['alarm-summary'],
    queryFn: () => get<{ open: number; crit: number; warn: number; info: number; pending: number; acknowledged: number }>('/api/v1/alarms/summary'),
    refetchInterval: 30_000,
  })
}

export function useAlarmDetail(id: number | undefined) {
  return useQuery({
    queryKey: ['alarm', id],
    queryFn: () => get<AlarmDetail>(`/api/v1/alarms/${id}`),
    enabled: !!id,
  })
}

export function useClosedRecent(days = 7) {
  return useQuery({
    queryKey: ['closed-recent', days],
    queryFn: () => get<{ code: string; title: string; level: string; ruleType: string; motorCode?: string; closedAt?: string; closeReason?: string; closedByName?: string; durationMin?: number | null }[]>('/api/v1/alarms/closed-recent', { days }),
    staleTime: 60_000,
  })
}

export function useAlarmActions() {
  const qc = useQueryClient()
  const { message } = App.useApp()
  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: ['alarms'] })
    void qc.invalidateQueries({ queryKey: ['alarm'] })
    void qc.invalidateQueries({ queryKey: ['alarm-summary'] })
    void qc.invalidateQueries({ queryKey: ['overview'] })
    void qc.invalidateQueries({ queryKey: ['motors'] })
  }
  return {
    ack: useMutation({
      mutationFn: (id: number) => post(`/api/v1/alarms/${id}/ack`),
      onSuccess: () => {
        invalidate()
        message.success('已认领')
      },
      onError: (e: Error) => message.error(e.message),
    }),
    close: useMutation({
      mutationFn: ({ id, resolution }: { id: number; resolution: string }) => post(`/api/v1/alarms/${id}/close`, { resolution }),
      onSuccess: () => {
        invalidate()
        message.success('已闭环')
      },
      onError: (e: Error) => message.error(e.message),
    }),
    reassign: useMutation({
      mutationFn: ({ id, targetUserId }: { id: number; targetUserId: number }) => post(`/api/v1/alarms/${id}/reassign`, { targetUserId }),
      onSuccess: () => {
        invalidate()
        message.success('已转派')
      },
      onError: (e: Error) => message.error(e.message),
    }),
  }
}

// ---- 采集健康（15s 轮询） ----
export function useSli(hours = 24) {
  return useQuery({
    queryKey: ['sli', hours],
    queryFn: () => get<Sli>('/api/v1/collection/sli', { hours }),
    refetchInterval: 15_000,
    staleTime: 15_000,
  })
}

export function useCycles() {
  return useQuery({
    queryKey: ['cycles'],
    queryFn: () => get<CycleRow[]>('/api/v1/collection/cycles', { limit: 40 }),
    refetchInterval: 15_000,
    staleTime: 15_000,
  })
}

export function useGatewayStates() {
  return useQuery({
    queryKey: ['gateway-states'],
    queryFn: () => get<GatewayState[]>('/api/v1/collection/gateways'),
    refetchInterval: 15_000,
    staleTime: 15_000,
  })
}

export function useRetries() {
  return useQuery({
    queryKey: ['retries'],
    queryFn: () => get<RetryRow[]>('/api/v1/collection/retries', { limit: 50 }),
    refetchInterval: 15_000,
    staleTime: 15_000,
  })
}

export function useSensorHealth(limit = 50) {
  return useQuery({
    queryKey: ['sensor-health', limit],
    queryFn: () => get<SensorHealth[]>('/api/v1/collection/sensor-health', { limit }),
    refetchInterval: 15_000,
    staleTime: 15_000,
  })
}

export function useReadFailures() {
  return useQuery({
    queryKey: ['read-failures'],
    queryFn: () => get<ReadFailureRow[]>('/api/v1/collection/read-failures', { limit: 60 }),
    refetchInterval: 15_000,
    staleTime: 15_000,
  })
}

export function useChain() {
  return useQuery({
    queryKey: ['chain'],
    queryFn: () => get<ChainStatus>('/api/v1/collection/chain'),
    refetchInterval: 15_000,
    staleTime: 15_000,
  })
}

export function useSystemStatus() {
  return useQuery({
    queryKey: ['system-status'],
    queryFn: () => get<{ collectorOnline: boolean; lastHeartbeatAt?: string | null; feishuWs: boolean; lastCycle?: { slotAt: string; finishedAt?: string | null; durationMs?: number | null; status: string; ok: number; total: number } | null }>('/api/v1/system/status'),
    refetchInterval: 30_000,
    staleTime: 30_000,
  })
}

// ---- 分析 ----
export function useScatter(mode: string) {
  return useQuery({
    queryKey: ['scatter', mode],
    queryFn: () => get<{ mode: string; items: { code: string; name: string; power: string; status: string; tempPct: number; loadPct: number; temp: number; tempLimit: number }[] }>('/api/v1/analysis/scatter', { mode }),
    staleTime: 60_000,
    refetchInterval: 60_000,
  })
}

export function useAnalysisStatus() {
  return useQuery({
    queryKey: ['analysis-status'],
    queryFn: () => get<{ operating: Record<string, number>; status: Record<string, number> }>('/api/v1/analysis/status'),
    staleTime: 60_000,
  })
}

export function useHeat() {
  return useQuery({
    queryKey: ['heat'],
    queryFn: () => get<{ lines: { code: string; name: string }[]; items: { line: string; hour: number; value: number }[] }>('/api/v1/analysis/heat'),
    staleTime: 300_000,
  })
}

export function usePowerCompare() {
  return useQuery({
    queryKey: ['power-compare'],
    queryFn: () => get<{ items: { power: string; total: number; abnormal: number; abnormalRate: number | null; status: Record<string, number> }[] }>('/api/v1/analysis/power-compare'),
    staleTime: 60_000,
  })
}

export function useAlarmWeek() {
  return useQuery({
    queryKey: ['alarm-week'],
    queryFn: () => get<{ items: { day: string; crit: number; warn: number; info: number }[] }>('/api/v1/analysis/alarm-week'),
    staleTime: 60_000,
  })
}

// ---- 拓扑 ----
export function useTopology() {
  return useQuery({
    queryKey: ['topology'],
    queryFn: () => get<{ gateways: TopologyGateway[] }>('/api/v1/topology'),
    refetchInterval: 30_000,
    staleTime: 30_000,
  })
}

// ---- 策略 ----
export function usePolicies() {
  return useQuery({
    queryKey: ['policies'],
    queryFn: () => get<PolicyTemplate[]>('/api/v1/policies'),
    staleTime: 60_000,
  })
}

export function usePolicyMutations() {
  const qc = useQueryClient()
  const { message } = App.useApp()
  return {
    save: useMutation({
      mutationFn: ({ id, payload, version }: { id?: number; payload: Record<string, unknown>; version?: number }) =>
        id ? put<PolicyTemplate>(`/api/v1/policies/${id}?version=${version ?? ''}`, payload) : post<PolicyTemplate>('/api/v1/policies', payload),
      onSuccess: () => {
        void qc.invalidateQueries({ queryKey: ['policies'] })
        message.success('模板已保存，下一周期生效')
      },
      onError: (e: Error) => message.error(e.message),
    }),
    remove: useMutation({
      mutationFn: (id: number) => del(`/api/v1/policies/${id}`),
      onSuccess: () => {
        void qc.invalidateQueries({ queryKey: ['policies'] })
        message.success('已删除')
      },
      onError: (e: Error) => message.error(e.message),
    }),
    preview: useMutation({
      mutationFn: (id: number) => post<{ count: number; motors: string[] }>('/api/v1/policies/preview', { id }),
    }),
  }
}

// ---- 设置 ----
export function useCollectSettings() {
  return useQuery({
    queryKey: ['settings-collect'],
    queryFn: () => get<CollectSettings>('/api/v1/settings/collect'),
    staleTime: 60_000,
  })
}

export function useNotifySettings() {
  return useQuery({
    queryKey: ['settings-notify'],
    queryFn: () => get<NotifySettings>('/api/v1/settings/notify'),
    staleTime: 60_000,
  })
}

export function useSaveCollectSettings() {
  const qc = useQueryClient()
  const { message } = App.useApp()
  return useMutation({
    mutationFn: (payload: CollectSettings) => put('/api/v1/settings/collect', payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['settings-collect'] })
      message.success('采集设置已保存，collector 下一周期生效')
    },
    onError: (e: Error) => message.error(e.message),
  })
}

export function useSaveNotifySettings() {
  const qc = useQueryClient()
  const { message } = App.useApp()
  return useMutation({
    mutationFn: (payload: NotifySettings) => put('/api/v1/settings/notify', payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['settings-notify'] })
      message.success('通知设置已保存')
    },
    onError: (e: Error) => message.error(e.message),
  })
}

// ---- 用户管理 ----
export function useUsers() {
  return useQuery({
    queryKey: ['users'],
    queryFn: () => get<UserOut[]>('/api/v1/users'),
    staleTime: 60_000,
  })
}

// ---- 审计 ----
export function useAuditLogs(action?: string) {
  return useQuery({
    queryKey: ['audit-logs', action],
    queryFn: () => get<PageData<AuditLogRow>>('/api/v1/audit-logs', { action, pageSize: 100 }),
    staleTime: 30_000,
    refetchInterval: 30_000,
  })
}

// ---- 登录 ----
export async function login(username: string, password: string) {
  return post<{ user: UserOut; mustChangePassword: boolean }>('/api/v1/auth/login', { username, password })
}

export async function logout() {
  return post('/api/v1/auth/logout')
}

export async function changePassword(oldPassword: string, newPassword: string) {
  return put('/api/v1/auth/password', { oldPassword, newPassword })
}
