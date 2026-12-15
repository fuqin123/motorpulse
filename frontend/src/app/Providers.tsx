import { App as AntdApp, ConfigProvider } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { compactTheme, lightTheme } from '../styles/theme'
import { useUi } from './store'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { refetchOnWindowFocus: true, retry: 1 },
    mutations: { retry: 0 },
  },
})

export function Providers({ children }: { children: React.ReactNode }) {
  const compact = useUi((s) => s.compact)
  return (
    <QueryClientProvider client={queryClient}>
      <ConfigProvider locale={zhCN} theme={compact ? compactTheme : lightTheme}>
        <AntdApp>{children}</AntdApp>
      </ConfigProvider>
    </QueryClientProvider>
  )
}
