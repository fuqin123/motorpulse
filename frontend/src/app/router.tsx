/* 路由（code-based，TanStack Router） */
import { createRootRoute, createRoute, createRouter, Outlet, useRouter } from '@tanstack/react-router'

/** 以 href 导航（SPA 内部跳转）。路由参数类型校验由各页面 useSearch + validateSearch 承担。 */
export function useNavHref() {
  const router = useRouter()
  return (href: string) => router.navigate({ href })
}

/** 用当前 URL search 打补丁后跳转 */
export function useNavSearch(basePath: string) {
  const router = useRouter()
  return (patch: Record<string, unknown>) => {
    const params = new URLSearchParams(window.location.search)
    for (const [k, v] of Object.entries(patch)) {
      if (v === undefined || v === null || v === '') params.delete(k)
      else params.set(k, String(v))
    }
    if (!('page' in patch)) params.delete('page')
    const qs = params.toString()
    router.navigate({ href: qs ? `${basePath}?${qs}` : basePath })
  }
}
import LoginPage from '../pages/Login'
import OverviewPage from '../pages/Overview'
import MotorsPage from '../pages/Motors'
import MotorDetailPage from '../pages/MotorDetail'
import AlarmsPage from '../pages/Alarms'
import AnalysisPage from '../pages/Analysis'
import CollectionPage from '../pages/Collection'
import TopologyPage from '../pages/Topology'
import PolicyPage from '../pages/Policy'
import MePage from '../pages/Me'
import { Providers } from './Providers'
import { ResponsiveLayout } from './MobileLayout'

const rootRoute = createRootRoute({
  component: () => (
    <Providers>
      <Outlet />
    </Providers>
  ),
})

const loginRoute = createRoute({ getParentRoute: () => rootRoute, path: '/login', component: LoginPage })

const appRoute = createRoute({
  getParentRoute: () => rootRoute,
  id: 'app',
  component: ResponsiveLayout,
})

const overviewRoute = createRoute({ getParentRoute: () => appRoute, path: '/', component: OverviewPage })
const motorsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/motors',
  validateSearch: (s: Record<string, unknown>) => ({
    q: (s.q as string | undefined),
    zone: (s.zone as string | undefined),
    line: (s.line as string | undefined),
    status: (s.status as string | undefined),
    power: (s.power as string | undefined),
    sort: (s.sort as string | undefined),
    order: (s.order as string | undefined),
    page: s.page ? Number(s.page) : undefined,
  }),
  component: MotorsPage,
})
const motorDetailRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/motors/$code',
  validateSearch: (s: Record<string, unknown>) => ({
    metric: (s.metric as string | undefined),
    range: (s.range as string | undefined),
    date: (s.date as string | undefined),
  }),
  component: MotorDetailPage,
})
const alarmsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/alarms',
  validateSearch: (s: Record<string, unknown>) => ({
    status: (s.status as string | undefined),
    level: (s.level as string | undefined),
    category: (s.category as string | undefined),
    motor: (s.motor as string | undefined),
    mine: s.mine === '1' || s.mine === true ? true : undefined,
    q: (s.q as string | undefined),
    alarm: s.alarm ? Number(s.alarm) : undefined,
    page: s.page ? Number(s.page) : undefined,
  }),
  component: AlarmsPage,
})
const analysisRoute = createRoute({ getParentRoute: () => appRoute, path: '/analysis', component: AnalysisPage })
const collectionRoute = createRoute({ getParentRoute: () => appRoute, path: '/collection', component: CollectionPage })
const topologyRoute = createRoute({ getParentRoute: () => appRoute, path: '/topology', component: TopologyPage })
const policyRoute = createRoute({ getParentRoute: () => appRoute, path: '/policy', component: PolicyPage })
const meRoute = createRoute({ getParentRoute: () => appRoute, path: '/me', component: MePage })

const routeTree = rootRoute.addChildren([
  loginRoute,
  appRoute.addChildren([
    overviewRoute,
    motorsRoute,
    motorDetailRoute,
    alarmsRoute,
    analysisRoute,
    collectionRoute,
    topologyRoute,
    policyRoute,
    meRoute,
  ]),
])

export const router = createRouter({ routeTree, defaultPreload: 'intent' })

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}
