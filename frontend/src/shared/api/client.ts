/* 统一接口客户端：Cookie 会话、统一错误 {code,message,details}、401 带回跳 */
export class ApiError extends Error {
  code: string
  status: number
  details?: unknown
  constructor(code: string, message: string, status: number, details?: unknown) {
    super(message)
    this.code = code
    this.status = status
    this.details = details
  }
}

export function gotoLogin() {
  const pathname = window.location.pathname + window.location.search
  if (!window.location.pathname.startsWith('/login')) {
    window.location.href = `/login?redirect=${encodeURIComponent(pathname)}`
  }
}

export async function api<T = unknown>(
  path: string,
  opts: { method?: string; body?: unknown; params?: Record<string, unknown> } = {},
): Promise<T> {
  const url = new URL(path, window.location.origin)
  if (opts.params) {
    for (const [k, v] of Object.entries(opts.params)) {
      if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, String(v))
    }
  }
  const resp = await fetch(url.toString(), {
    method: opts.method ?? 'GET',
    headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'motorpulse' },
    credentials: 'include',
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  })
  if (resp.status === 401) {
    gotoLogin()
    throw new ApiError('UNAUTHORIZED', '未登录或会话已过期', 401)
  }
  const data = await resp.json().catch(() => ({}))
  if (!resp.ok) {
    const err = data as { code?: string; message?: string; details?: unknown }
    throw new ApiError(err.code ?? 'ERROR', err.message ?? `请求失败（${resp.status}）`, resp.status, err.details)
  }
  return data as T
}

export const get = <T = unknown>(path: string, params?: Record<string, unknown>) => api<T>(path, { params })
export const post = <T = unknown>(path: string, body?: unknown) => api<T>(path, { method: 'POST', body })
export const put = <T = unknown>(path: string, body?: unknown) => api<T>(path, { method: 'PUT', body })
export const del = <T = unknown>(path: string) => api<T>(path, { method: 'DELETE' })
